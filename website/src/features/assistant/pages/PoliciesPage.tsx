import { FileUp, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";

import { useAuth } from "../../../auth/AuthContext";
import { Button, DataTable, ErrorState, Field, PageHeader, useToast } from "../../../components/ui";
import { useAsync } from "../../../hooks/useAsync";
import { useConfirm } from "../../../hooks/useConfirm";
import { formatDateTime } from "../../../lib/format";
import { assistantApi } from "../api";
import type { PolicyDocument } from "../types";

/** The approved manuals and policies the assistant quotes from (user story F-10.3). Admins add and remove them. */
export function PoliciesPage() {
  const { session } = useAuth();
  const admin = session?.role === "ADMIN";
  const toast = useToast();
  const { confirm, dialog } = useConfirm();
  const documents = useAsync(() => assistantApi.policies(), []);
  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [formKey, setFormKey] = useState(0); // a new key empties the file input
  const [busy, setBusy] = useState(false);

  async function add(event: FormEvent) {
    event.preventDefault();
    if (!file || !title.trim()) return;
    setBusy(true);
    try {
      await assistantApi.addPolicy(title.trim(), file);
      toast("success", "Document added. The assistant can quote it now.");
      setTitle("");
      setFile(null);
      setFormKey((k) => k + 1);
      documents.reload();
    } catch (e) {
      toast("error", e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function remove(d: PolicyDocument) {
    const answer = await confirm({
      title: "Remove this document?",
      message: `The assistant will no longer answer from "${d.title}".`,
      confirmLabel: "Remove document",
      tone: "danger",
    });
    if (!answer.confirmed) return;
    try {
      await assistantApi.removePolicy(d.id);
      toast("success", "Document removed.");
      documents.reload();
    } catch (e) {
      toast("error", e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <section>
      <PageHeader
        back={{ to: "/assistant", label: "AI Investigation" }}
        title="Policy documents"
        description="Approved security manuals and policies. The assistant answers policy questions with quotes from these documents."
      />
      {admin && (
        <form key={formKey} className="card stack" onSubmit={(e) => void add(e)} aria-label="Add a document">
          <Field label="Title" required>
            <input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label="Document" required hint="PDF, .txt or .md, up to 10 MB. Only its text is kept; a scanned PDF has none.">
            <input type="file" accept=".pdf,.txt,.md" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </Field>
          <div className="actions">
            <Button type="submit" icon={FileUp} loading={busy} disabled={!file || !title.trim()}>
              Add document
            </Button>
          </div>
        </form>
      )}
      <section className="card">
        {documents.error ? (
          <ErrorState error={documents.error} onRetry={documents.reload} />
        ) : (
          <DataTable
            caption="Policy documents"
            columns={[
              { key: "title", header: "Title", render: (d) => d.title },
              { key: "file", header: "File", render: (d) => d.file_name },
              { key: "pages", header: "Pages", align: "right", render: (d) => d.page_count },
              { key: "added", header: "Added", render: (d) => `${formatDateTime(d.created_at)} by ${d.uploaded_by_name}` },
              ...(admin
                ? [{ key: "remove", header: "", render: (d: PolicyDocument) => (
                    <Button size="sm" variant="secondary" icon={Trash2} aria-label={`Remove ${d.title}`} onClick={() => void remove(d)}>
                      Remove
                    </Button>
                  ) }]
                : []),
            ]}
            rows={documents.data ?? []}
            rowKey={(d) => d.id}
            loading={documents.loading && !documents.data}
            empty="No documents yet."
          />
        )}
      </section>
      {dialog}
    </section>
  );
}
