import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import {
  ClipboardCheck,
  FileText,
  Fingerprint,
  Home,
  Menu,
  ScanSearch,
  ShieldCheck,
  UserRound,
  X,
} from 'lucide-react';
import type { AppWorkflow } from '../types/workflow';

const navigation: Array<{ id: AppWorkflow; label: string; icon: typeof Home }> = [
  { id: 'today', label: 'Today', icon: Home },
  { id: 'opportunities', label: 'Opportunities', icon: FileText },
  { id: 'audit', label: 'Audit new sources', icon: ScanSearch },
  { id: 'applications', label: 'Application tracker', icon: ClipboardCheck },
  { id: 'documents', label: 'Document center', icon: ShieldCheck },
  { id: 'profile', label: 'Student profile', icon: UserRound },
];

export default function AppShell({
  activeWorkflow,
  status,
  onNavigate,
  children,
}: {
  activeWorkflow: AppWorkflow;
  status: string;
  onNavigate: (workflow: AppWorkflow) => void;
  children: ReactNode;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const sidebarRef = useRef<HTMLElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const firstItem = sidebarRef.current?.querySelector<HTMLButtonElement>('.app-nav-link[aria-current="page"]');
    firstItem?.focus();
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        closeMenu();
        return;
      }
      if (event.key !== 'Tab') return;
      const items = sidebarRef.current?.querySelectorAll<HTMLElement>('a[href], button:not(:disabled)');
      if (!items?.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [menuOpen]);

  function navigate(workflow: AppWorkflow) {
    onNavigate(workflow);
    closeMenu();
  }

  function closeMenu() {
    setMenuOpen(false);
    if (window.matchMedia('(max-width: 760px)').matches) menuButtonRef.current?.focus();
  }

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">Skip to content</a>
      {menuOpen && <button className="sidebar-backdrop" type="button" aria-label="Close navigation" onClick={closeMenu} />}
      <aside className={`app-sidebar ${menuOpen ? 'is-open' : ''}`} ref={sidebarRef} aria-label="Workspace navigation">
        <a className="brand" href="#top" onClick={(event) => { event.preventDefault(); navigate('today'); }}>
          <span className="brand-mark"><Fingerprint size={21} /></span>
          GrantProof<span className="brand-dot">.</span>
        </a>
        <div className="sidebar-section-label">WORKSPACE</div>
        <nav id="workspace-navigation" className="app-navigation" aria-label="Primary workflows">
          {navigation.map(({ id, label, icon: Icon }) => (
            <button
              type="button"
              key={id}
              className="app-nav-link"
              aria-current={activeWorkflow === id ? 'page' : undefined}
              onClick={() => navigate(id)}
            >
              <Icon size={17} aria-hidden="true" />
              <span>{label}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <span className={`sidebar-status ${status === 'AUDIT READY' ? '' : 'status-warning'}`}><span className="live-dot" />{status}</span>
          <span className="sidebar-note">Evidence before assurance.</span>
        </div>
        <button className="sidebar-close" type="button" onClick={closeMenu} aria-label="Close navigation">
          <X size={19} />
        </button>
      </aside>

      <div className="app-main">
        <header className="app-topbar">
          <button
            ref={menuButtonRef}
            className="menu-toggle"
            type="button"
            aria-label={menuOpen ? 'Close navigation' : 'Open navigation'}
            aria-expanded={menuOpen}
            aria-controls="workspace-navigation"
            onClick={() => setMenuOpen((open) => !open)}
          >
            {menuOpen ? <X size={19} /> : <Menu size={19} />}
          </button>
          <span className="topbar-title">{navigation.find((item) => item.id === activeWorkflow)?.label}</span>
          <span className={`topbar-status ${status === 'AUDIT READY' ? '' : 'status-warning'}`}><span className="live-dot" />{status}</span>
        </header>
        <main className="shell app-content" id="main-content" tabIndex={-1}>
          {children}
          <footer className="app-footer"><span>GRANTPROOF · SCHOLARSHIP RESEARCH AND APPLICATION SUPPORT</span><span>Evidence before assurance.</span></footer>
        </main>
      </div>
    </div>
  );
}
