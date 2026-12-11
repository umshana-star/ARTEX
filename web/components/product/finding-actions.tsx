"use client";

import { Check, RotateCcw, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiFieldsError, clientSend } from "@/lib/phase4";

export function VerificationActions({
  findingId,
  status,
  isOperator,
}: {
  findingId: string;
  status: "unverified" | "confirmed" | "rejected";
  isOperator: boolean;
}) {
  const router = useRouter();
  const { push } = useToast();
  const [pending, setPending] = useState<string | null>(null);
  const [note, setNote] = useState("");

  async function setStatus(next: "confirmed" | "rejected" | "unverified") {
    setPending(next);
    try {
      await clientSend(`/api/findings/${findingId}/verification`, "POST", {
        status: next,
        note: note.trim(),
      });
      push(
        next === "confirmed"
          ? "Finding confirmed. The audit trail records who and when."
          : next === "rejected"
            ? "Finding rejected. The audit trail records who and when."
            : "Verification cleared. The finding is unverified again.",
        "success",
      );
      setNote("");
      router.refresh();
    } catch (error) {
      push(
        error instanceof ApiFieldsError
          ? error.message
          : "Could not save the verification. Check the API and try again.",
        "error",
      );
    } finally {
      setPending(null);
    }
  }

  if (!isOperator) {
    return (
      <p className="text-[12px] text-muted">
        Verification is disabled for your role. Only an operator can confirm or reject a finding.
      </p>
    );
  }

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="primary" loading={pending === "confirmed"}
          disabled={status === "confirmed" || pending !== null}
          icon={<Check className="size-3.5" aria-hidden="true" />}
          onClick={() => void setStatus("confirmed")}>
          Confirm
        </Button>
        <Button size="sm" variant="danger" loading={pending === "rejected"}
          disabled={status === "rejected" || pending !== null}
          icon={<X className="size-3.5" aria-hidden="true" />}
          onClick={() => void setStatus("rejected")}>
          Reject
        </Button>
        {status !== "unverified" ? (
          <Button size="sm" variant="ghost" disabled={pending !== null}
            onClick={() => void setStatus("unverified")}>
            Clear verification
          </Button>
        ) : null}
      </div>
      <Input label="Verification note (optional)" value={note}
        placeholder="How you checked it" maxLength={2000}
        onChange={(event) => setNote(event.target.value)} />
    </div>
  );
}

export function RequestRetest({ findingId, isOperator }: { findingId: string; isOperator: boolean }) {
  const router = useRouter();
  const { push } = useToast();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setPending(true);
    try {
      await clientSend(`/api/findings/${findingId}/retests`, "POST", { note: note.trim() });
      setOpen(false);
      setNote("");
      push("Retest requested. It is listed as pending until a run records a result.", "success");
      router.refresh();
    } catch (error) {
      push(
        error instanceof ApiFieldsError
          ? error.message
          : "Could not request a retest. Check the API and try again.",
        "error",
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <>
      <Button size="sm" variant="secondary" disabled={!isOperator}
        title={isOperator ? undefined : "Only an operator can request a retest"}
        icon={<RotateCcw className="size-3.5" aria-hidden="true" />}
        onClick={() => setOpen(true)}>
        Request retest
      </Button>
      {!isOperator ? (
        <p className="mt-1 text-[11px] text-muted">Only an operator can request a retest.</p>
      ) : null}
      <Modal open={open} onClose={() => setOpen(false)} title="Request a retest"
        description="Creates a pending attempt for this finding. A result is recorded by the run that retests it."
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="primary" loading={pending} onClick={submit}>Request retest</Button>
          </>
        }>
        <form onSubmit={submit} className="space-y-3">
          <Input label="Note (optional)" value={note} maxLength={2000}
            placeholder="What should the retest check?" hint="Recorded with the attempt and in the audit trail."
            onChange={(event) => setNote(event.target.value)} />
        </form>
      </Modal>
    </>
  );
}
