"use client";

import { Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { useToast } from "@/components/ui/toast";

/**
 * The real start-of-assessment flow: POST /assessments (operator only).
 * A new assessment starts as a draft; authorization is a separate operator
 * action in the API. Nothing is simulated.
 */
export function NewAssessmentButton() {
  const router = useRouter();
  const { push } = useToast();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [kind, setKind] = useState("domain");
  const [value, setValue] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      const res = await fetch("/api/artex/assessments", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          name: name.trim(),
          targets: value.trim() ? [{ kind, value: value.trim() }] : [],
        }),
      });
      if (res.status === 403) {
        setError("Only the operator can create an assessment.");
        return;
      }
      if (!res.ok) {
        let message = `Could not create the assessment (HTTP ${res.status}).`;
        try {
          const body = (await res.json()) as { error?: { message?: string } };
          if (body.error?.message) message = body.error.message;
        } catch {
          // keep the status message
        }
        setError(message);
        return;
      }
      const created = (await res.json()) as { name: string };
      setOpen(false);
      setName("");
      setValue("");
      push(`Draft assessment “${created.name}” created. Authorize it to allow runs.`, "success");
      router.refresh();
    } catch {
      setError("Could not reach the API. Check the backend and try again.");
    } finally {
      setPending(false);
    }
  }

  return (
    <>
      <Button variant="primary" icon={<Plus className="size-4" aria-hidden="true" />}
        onClick={() => setOpen(true)}>
        Start an assessment
      </Button>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title="Start an assessment"
        description="Creates a draft with one authorized scope target. The operator authorizes it next."
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="primary" onClick={submit} loading={pending}>Create draft</Button>
          </>
        }
      >
        <form onSubmit={submit} className="space-y-3.5">
          <Input
            label="Assessment name"
            placeholder="Acme external review"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
          />
          <Select
            label="Scope kind"
            value={kind}
            onChange={(e) => setKind(e.target.value)}
            options={[
              { value: "domain", label: "Domain" },
              { value: "ip", label: "IP address" },
              { value: "cidr", label: "CIDR range" },
            ]}
          />
          <Input
            label="Scope target"
            hint="Only targets you are authorized to test. Nothing is contacted when the draft is created."
            placeholder="app.example.com"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            required
          />
          {error ? (
            <p role="alert" className="rounded-md border border-[rgba(248,113,113,0.35)] bg-[rgba(248,113,113,0.1)] px-3 py-2 text-[13px] text-[#fecaca]">
              {error}
            </p>
          ) : null}
        </form>
      </Modal>
    </>
  );
}
