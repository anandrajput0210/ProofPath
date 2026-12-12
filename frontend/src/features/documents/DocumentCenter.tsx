import type { FormEvent } from 'react';
import { FileText, ShieldCheck } from 'lucide-react';

export type WorkspaceDocument = {
  id: string;
  category: string;
  label: string;
  status: 'missing' | 'uploaded' | 'needs_review' | 'user_confirmed' | 'issuer_verified' | 'expired' | 'rejected';
  originalFilename?: string | null;
  updatedAt: string;
};

function statusLabel(status: string): string {
  return status.replaceAll('_', ' ');
}

export default function DocumentCenter({
  documents,
  label,
  category,
  busy,
  apiBase,
  onLabelChange,
  onCategoryChange,
  onAdd,
  onStatusChange,
  onUpload,
}: {
  documents: WorkspaceDocument[];
  label: string;
  category: string;
  busy: boolean;
  apiBase: string;
  onLabelChange: (value: string) => void;
  onCategoryChange: (value: string) => void;
  onAdd: (event: FormEvent<HTMLFormElement>) => void;
  onStatusChange: (document: WorkspaceDocument, status: 'missing' | 'uploaded') => void;
  onUpload: (document: WorkspaceDocument, file: File) => void;
}) {
  return (
    <section className="grantly-section">
      <div className="grantly-section-heading">
        <div><span className="step-label">DOCUMENT CHECKLIST</span><h2>Document center</h2><p>Track document records separately from source PDFs. Uploading does not verify a document or its issuer.</p></div>
        <span className="grantly-count">{documents.length} records</span>
      </div>
      <div className="grantly-panel">
        <form className="grantly-document-form" onSubmit={onAdd}>
          <label className="field-label">Document name<input required value={label} onChange={(event) => onLabelChange(event.target.value)} maxLength={200} placeholder="Academic transcript" /></label>
          <label className="field-label">Category<select value={category} onChange={(event) => onCategoryChange(event.target.value)}><option>Academic</option><option>Financial</option><option>Identity</option><option>Other</option></select></label>
          <button className="secondary-button" type="submit" disabled={busy || !label.trim()}>Add document record</button>
        </form>
        {!documents.length ? (
          <div className="grantly-empty"><FileText size={19} /><div><strong>No document records yet</strong><p>Add a record to track a required document; this alone does not mean a file was uploaded or verified.</p></div></div>
        ) : (
          <div className="grantly-document-list">{documents.map((document) => <article key={document.id}>
            <div><strong>{document.label}</strong><span>{document.category} · {statusLabel(document.status)}</span></div>
            <div className="grantly-document-actions">
              {document.status !== 'issuer_verified' && <select aria-label={`Set ${document.label} status`} value={document.status} disabled={busy} onChange={(event) => onStatusChange(document, event.target.value === 'uploaded' ? 'uploaded' : 'missing')}><option value="missing">Missing</option><option value="uploaded">Uploaded, unverified</option></select>}
              <label className="secondary-button grantly-upload-button">Upload private file
                <input type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" disabled={busy} onChange={(event) => { const file = event.target.files?.[0]; if (file) onUpload(document, file); event.target.value = ''; }} />
              </label>
              {document.originalFilename && <a className="secondary-button" href={`${apiBase}/api/grantly/documents/${encodeURIComponent(document.id)}/download`} target="_blank" rel="noreferrer">Preview</a>}
              {document.status === 'issuer_verified' && <span className="grantly-verified"><ShieldCheck size={13} /> Issuer verified</span>}
              {document.status === 'user_confirmed' && <span className="grantly-muted">User confirmed</span>}
              {document.status === 'expired' && <span className="grantly-muted">Expired</span>}
            </div>
          </article>)}</div>
        )}
      </div>
    </section>
  );
}
