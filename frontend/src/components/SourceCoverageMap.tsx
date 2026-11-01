import { useEffect, useId, useMemo, useRef, useState } from 'react';
import type { MouseEvent, ReactNode } from 'react';
import { AlertCircle, CheckCircle2, ChevronDown, FileText, Globe, Info, ShieldAlert, X } from 'lucide-react';
import type { AuditResult, VerifiedClaim } from '../App';
import { buildSourceCoverageMap, type CoverageCell, type CoverageSource, type SourceCoverageSignal } from '../features/reporting/coverageMapModel';

type SourceCoverageMapProps = {
  report: AuditResult;
  renderEvidence: (claim: VerifiedClaim) => ReactNode;
};

type ActiveEvidenceSelection = { sourceId: string; requirementKey: string };

function signalLabel(signal: SourceCoverageSignal): string {
  return signal;
}

function SourceTypeIcon({ type }: { type: string }) {
  if (type === 'PDF') return <FileText size={14} aria-hidden="true" />;
  if (type === 'Webpage') return <Globe size={14} aria-hidden="true" />;
  return <Info size={14} aria-hidden="true" />;
}

function SourceHeader({ source }: { source: CoverageSource }) {
  return (
    <div className="source-coverage-source-header">
      <span className="source-coverage-source-icon"><SourceTypeIcon type={source.sourceType} /></span>
      <span className="source-coverage-source-title">{source.title}</span>
      <span className="source-coverage-source-type">{source.sourceType}</span>
    </div>
  );
}

function CoverageSignals({ signals, stateLabel }: { signals: SourceCoverageSignal[]; stateLabel: string }) {
  const visible = signals.filter((signal) => signal !== stateLabel);
  if (visible.length === 0) return null;
  return (
    <div className="source-coverage-signals" aria-label="Additional evidence context">
      {visible.map((signal) => <span className={`source-coverage-signal signal-${signal.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`} key={signal}>{signalLabel(signal)}</span>)}
    </div>
  );
}

function CoverageCellContent({
  cell,
  source,
  requirementName,
  isActive,
  onInspect,
}: {
  cell: CoverageCell;
  source: CoverageSource;
  requirementName: string;
  isActive: boolean;
  onInspect: (event: MouseEvent<HTMLButtonElement>) => void;
}) {
  const sourceDescription = `${source.title} (${source.sourceType})`;
  if (cell.canInspect) {
    return (
      <div className="source-coverage-cell-content">
        <button
          type="button"
          className={`source-coverage-cell-action state-${cell.state}`}
          onClick={onInspect}
          aria-label={`Inspect ${cell.claims.length} quotation-matched ${cell.claims.length === 1 ? 'claim' : 'claims'} for ${requirementName} in ${sourceDescription}`}
          aria-pressed={isActive}
        >
          <span className="source-coverage-state-label"><CheckCircle2 size={13} aria-hidden="true" /> {cell.stateLabel}</span>
          <span className="source-coverage-count">{cell.claims.length} {cell.claims.length === 1 ? 'quotation' : 'quotations'}</span>
        </button>
        <CoverageSignals signals={cell.signals} stateLabel={cell.stateLabel} />
        {cell.explanation && (cell.signals.includes('Review incomplete') || cell.signals.includes('Review status unavailable')) && <p className="source-coverage-cell-note">{cell.explanation}</p>}
      </div>
    );
  }

  return (
    <div className="source-coverage-cell-content">
      <div className={`source-coverage-state state-${cell.state}`}>
        {cell.state === 'unable' ? <AlertCircle size={13} aria-hidden="true" /> : cell.state === 'incomplete' ? <ShieldAlert size={13} aria-hidden="true" /> : <Info size={13} aria-hidden="true" />}
        <span>{cell.stateLabel}</span>
      </div>
      <CoverageSignals signals={cell.signals} stateLabel={cell.stateLabel} />
      <p className="source-coverage-cell-note">{cell.explanation}</p>
    </div>
  );
}

export default function SourceCoverageMap({ report, renderEvidence }: SourceCoverageMapProps) {
  const model = useMemo(() => buildSourceCoverageMap(report), [report]);
  const [activeSelection, setActiveSelection] = useState<ActiveEvidenceSelection | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const panelHeadingRef = useRef<HTMLHeadingElement | null>(null);
  const wasOpenRef = useRef(false);
  const id = useId();

  const activeCell = model.status === 'ready' && activeSelection
    ? model.rows.find((row) => row.requirementKey === activeSelection.requirementKey)?.cells.find((cell) => cell.sourceId === activeSelection.sourceId) || null
    : null;
  const activeSource = model.status === 'ready' && activeSelection
    ? model.sources.find((source) => source.sourceId === activeSelection.sourceId) || null
    : null;
  const activeRequirement = model.status === 'ready' && activeSelection
    ? model.rows.find((row) => row.requirementKey === activeSelection.requirementKey) || null
    : null;

  useEffect(() => {
    if (activeSelection && !activeCell) {
      setActiveSelection(null);
      return;
    }
    if (activeSelection && activeCell && activeSource && activeRequirement) {
      panelHeadingRef.current?.focus();
      wasOpenRef.current = true;
      return;
    }
    if (wasOpenRef.current) {
      triggerRef.current?.focus();
      wasOpenRef.current = false;
    }
  }, [activeSelection, activeCell, activeSource, activeRequirement]);

  function handleInspect(sourceId: string, requirementKey: string, event: MouseEvent<HTMLButtonElement>) {
    triggerRef.current = event.currentTarget;
    if (activeSelection?.sourceId === sourceId && activeSelection.requirementKey === requirementKey) {
      setActiveSelection(null);
      return;
    }
    setActiveSelection({ sourceId, requirementKey });
  }

  function closeEvidence() {
    setActiveSelection(null);
  }

  if (model.status === 'unavailable') {
    return (
      <section className="source-coverage-section" aria-labelledby={`${id}-title`}>
        <div className="section-title-row"><div><span className="step-label">SOURCE COVERAGE MAP</span><h2 id={`${id}-title`}>Evidence by source and requirement</h2></div></div>
        <div className="source-coverage-unavailable"><Info size={17} /><p>{model.reason}</p></div>
      </section>
    );
  }

  return (
    <section className="source-coverage-section" aria-labelledby={`${id}-title`}>
      <div className="section-title-row source-coverage-heading">
        <div>
          <span className="step-label">RUN-SCOPED SOURCE COVERAGE</span>
          <h2 id={`${id}-title`}>Evidence by source and requirement</h2>
          <p>Each cell reflects only accepted claims and processing metadata saved with this report.</p>
        </div>
        <span className="muted-label">{model.rows.length} requirement(s) · {model.sources.length} source(s)</span>
      </div>

      {model.metadataNotice && <div className="source-coverage-metadata-notice"><Info size={15} /><span>{model.metadataNotice}</span></div>}

      <div className="source-coverage-table-wrap">
        <table className="source-coverage-table">
          <caption className="sr-only">Source coverage map. Rows are requirements enabled in this analysis run; columns are sources selected in the same run.</caption>
          <thead>
            <tr>
              <th scope="col" className="coverage-requirement-header">Requirement</th>
              {model.sources.map((source) => <th scope="col" key={source.sourceId}><SourceHeader source={source} /></th>)}
            </tr>
          </thead>
          <tbody>
            {model.rows.map((row) => (
              <tr key={row.requirementKey}>
                <th scope="row" className="coverage-requirement-cell">{row.requirementName}</th>
                {row.cells.map((cell) => {
                  const source = model.sources.find((item) => item.sourceId === cell.sourceId)!;
                  const isActive = activeSelection?.sourceId === cell.sourceId && activeSelection.requirementKey === cell.requirementKey;
                  return (
                    <td key={`${row.requirementKey}:${cell.sourceId}`}>
                      <CoverageCellContent
                        cell={cell}
                        source={source}
                        requirementName={row.requirementName}
                        isActive={isActive}
                        onInspect={(event) => handleInspect(cell.sourceId, cell.requirementKey, event)}
                      />
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="source-coverage-mobile" role="group" aria-labelledby={`${id}-title`}>
        {model.rows.map((row) => {
          return (
            <details className="source-coverage-mobile-row" key={row.requirementKey}>
              <summary>
                <span>{row.requirementName}</span>
                <span className="mobile-source-count">{row.cells.filter((cell) => cell.canInspect).length} source(s) with evidence</span>
                <ChevronDown size={16} aria-hidden="true" />
              </summary>
              <div className="source-coverage-mobile-sources">
                {row.cells.map((cell) => {
                  const source = model.sources.find((item) => item.sourceId === cell.sourceId)!;
                  const isActive = activeSelection?.sourceId === cell.sourceId && activeSelection.requirementKey === cell.requirementKey;
                  return (
                    <article className="source-coverage-mobile-source" key={`${row.requirementKey}:${cell.sourceId}`}>
                      <SourceHeader source={source} />
                      <CoverageCellContent
                        cell={cell}
                        source={source}
                        requirementName={row.requirementName}
                        isActive={isActive}
                        onInspect={(event) => handleInspect(cell.sourceId, cell.requirementKey, event)}
                      />
                    </article>
                  );
                })}
              </div>
            </details>
          );
        })}
      </div>

      {activeCell && activeSource && activeRequirement && (
        <section
          className="source-coverage-evidence-panel"
          role="region"
          aria-labelledby={`${id}-evidence-title`}
          onKeyDown={(event) => { if (event.key === 'Escape') closeEvidence(); }}
        >
          <div className="source-coverage-evidence-heading">
            <div>
              <span className="step-label">MATCHED SOURCE EVIDENCE</span>
              <h3 id={`${id}-evidence-title`} ref={panelHeadingRef} tabIndex={-1}>
                {activeRequirement.requirementName} · {activeSource.title}
              </h3>
              <p>{activeCell.claims.length} accepted {activeCell.claims.length === 1 ? 'claim' : 'claims'} with quotation matches from this source in the selected run.</p>
              {activeSource.sourceUrl && <a className="source-link" href={activeSource.sourceUrl} target="_blank" rel="noreferrer">Open original source</a>}
            </div>
            <button className="secondary-button source-coverage-close" type="button" onClick={closeEvidence} aria-label="Close source evidence panel"><X size={15} /> Close</button>
          </div>
          <div className="source-coverage-evidence-list">
            {activeCell.claims.map((claim) => renderEvidence(claim))}
          </div>
        </section>
      )}

      <div className="source-coverage-legend" role="group" aria-label="Source coverage map legend">
        <strong>Legend</strong>
        <span><i className="legend-dot legend-evidence" /> Evidence identified</span>
        <span><i className="legend-dot legend-no-evidence" /> No validated evidence identified</span>
        <span><i className="legend-dot legend-unable" /> Unable to assess</span>
        <span><i className="legend-dot legend-incomplete" /> Review incomplete</span>
      </div>
      <p className="source-coverage-limitation">Evidence presence does not establish completeness. Findings apply only to the material successfully analyzed in this run. “No validated evidence identified” is not proof that the information does not exist.</p>
    </section>
  );
}
