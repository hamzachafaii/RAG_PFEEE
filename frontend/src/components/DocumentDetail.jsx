import React, { useState } from "react";

const C = {
  ink: "#1e1b4b",
  body: "#3f3d56",
  muted: "#7b7994",
  accent: "#5b43e6",
  accentHover: "#4c36d4",
  tint: "#efebfd",
  border: "#e6e2f5",
  white: "#ffffff",
  pdf: "#e5484d",
  pdfTint: "#fde8ea",
};

const FONT = "Inter, system-ui, -apple-system, 'Segoe UI', sans-serif";

// Rules Tailwind's core utilities can't express: hover states and the responsive grid.
const EXTRA_CSS = `
  .doc-grid {
    display: grid;
    gap: 16px;
    grid-template-columns: minmax(0, 2.1fr) minmax(0, 1fr);
    align-items: start;
  }
  @media (max-width: 760px) {
    .doc-grid { grid-template-columns: minmax(0, 1fr); }
  }
  .doc-btn { transition: background 150ms ease, border-color 150ms ease; }
  .doc-btn-primary:hover { background: ${C.accentHover} !important; }
  .doc-btn-outline:hover { background: ${C.tint} !important; }
  .doc-icon-btn:hover { background: ${C.tint} !important; }
  .doc-tab:hover { color: ${C.ink} !important; }
`;

/* ---------- Icons ---------- */
const Svg = ({ size = 18, strokeWidth = 1.8, children, ...rest }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth={strokeWidth}
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
    {...rest}
  >
    {children}
  </svg>
);

const ArrowLeftIcon = (p) => (
  <Svg {...p}><path d="M19 12H5" /><path d="M12 19l-7-7 7-7" /></Svg>
);
const FileIcon = (p) => (
  <Svg {...p}>
    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
    <path d="M14 2v6h6" />
  </Svg>
);
const EyeIcon = (p) => (
  <Svg {...p}>
    <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
    <circle cx="12" cy="12" r="3" />
  </Svg>
);
const ListIcon = (p) => (
  <Svg {...p}>
    <path d="M9 6h12M9 12h12M9 18h12" />
    <path d="M3.5 6h.01M3.5 12h.01M3.5 18h.01" strokeWidth={2.6} />
  </Svg>
);
const UserIcon = (p) => (
  <Svg {...p}>
    <circle cx="12" cy="8" r="4" />
    <path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7" />
  </Svg>
);
const MetaIcon = (p) => (
  <Svg {...p}>
    <rect x="4" y="3" width="16" height="18" rx="2" />
    <path d="M8 8h8M8 12h8M8 16h5" />
  </Svg>
);
const ChecklistIcon = (p) => (
  <Svg {...p}>
    <rect x="3" y="4" width="18" height="17" rx="2" />
    <path d="M8 12l2 2 4-4" />
    <path d="M8 2v4M16 2v4" />
  </Svg>
);
const CalendarIcon = (p) => (
  <Svg {...p}>
    <rect x="3" y="4" width="18" height="18" rx="2" />
    <path d="M16 2v4M8 2v4M3 10h18" />
  </Svg>
);
const DatabaseIcon = (p) => (
  <Svg {...p}>
    <ellipse cx="12" cy="5" rx="8" ry="3" />
    <path d="M20 5v14c0 1.66-3.6 3-8 3s-8-1.34-8-3V5" />
    <path d="M20 12c0 1.66-3.6 3-8 3s-8-1.34-8-3" />
  </Svg>
);
const BuildingIcon = (p) => (
  <Svg {...p}>
    <path d="M3 21h18" />
    <path d="M5 21V9l7-5 7 5v12" />
    <path d="M9 21v-5h6v5" />
    <path d="M9 11h6" />
  </Svg>
);
const BoltIcon = (p) => (
  <Svg {...p}><path d="M13 2L4 14h7l-1 8 9-12h-7z" /></Svg>
);
const DownloadIcon = (p) => (
  <Svg {...p}><path d="M12 3v12M7 10l5 5 5-5M5 21h14" /></Svg>
);
const ChevronDownIcon = (p) => (
  <Svg {...p}><path d="M6 9l6 6 6-6" /></Svg>
);
const ExpandIcon = (p) => (
  <Svg {...p}><path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7" /></Svg>
);

const TABS = [
  { id: "apercu", label: "Aperçu", Icon: EyeIcon },
  { id: "auteurs", label: "Auteurs", Icon: UserIcon },
  { id: "meta", label: "Métadonnées", Icon: MetaIcon },
];

const PREVIEW_LINES = [70, 100, 100, 40, 100, 100, 85, 100, 60];

export default function DocumentDetail({
  title = "Adhérents à l'AI Tous Rendo",
  updatedAt = "04/12/2026",
  size = "245 Ko",
  tags = ["IATD", "Règlement", "Université"],
  author = "Nom de l'auteur",
  supervisor = "Nom de l'encadrant",
  contentPreview = "Ce document fournit la liste complète des adhérents à l'AI Tous Rendo, incluant leurs noms, rôles et informations pertinentes. Il peut également inclure les modalités d'adhésion et les événements associés.",
  contentDetail = " Les membres y sont classés par filière et par rôle, avec les dates d'adhésion lorsqu'elles sont disponibles.",
  onBack,
  onDownload,
  onView,
}) {
  const [activeTab, setActiveTab] = useState("apercu");
  const [expanded, setExpanded] = useState(false);

  const info = [
    { label: "Date de mise à jour", value: updatedAt, Icon: CalendarIcon },
    { label: "Type de document", value: "PDF", Icon: FileIcon },
    { label: "Taille du fichier", value: size, Icon: DatabaseIcon },
    { label: "Filière concernée", value: tags[0] ?? "—", Icon: BuildingIcon },
  ];

  const authors = (author || '').split(',').map(s => s.trim()).filter(Boolean)
  const people = [
    ...(authors.length ? authors : [{ role: 'Auteur', name: '—' }]).map(name => ({ role: 'Auteur' , name })),
    { role: 'Encadrant', name: supervisor || '—' },
  ];

  const sectionTitle = {
    margin: "0 0 10px",
    display: "flex",
    alignItems: "center",
    gap: 6,
    fontSize: 13,
    fontWeight: 600,
    color: C.ink,
  };

  return (
    <div
      className="w-full rounded-3xl p-4"
      style={{
        fontFamily: FONT,
        color: C.ink,
        background: "linear-gradient(160deg, #f7f5fd 0%, #efeafb 100%)",
        border: `1px solid ${C.border}`,
      }}
    >
      <style>{EXTRA_CSS}</style>

      {/* Top bar */}
      <div className="mb-3 flex items-center">
        <button
          type="button"
          onClick={onBack}
          className="doc-icon-btn doc-btn inline-flex items-center gap-2 rounded-lg px-2 py-1.5"
          style={{
            background: "transparent",
            border: "none",
            color: C.ink,
            fontSize: 14,
            fontWeight: 500,
            cursor: "pointer",
          }}
        >
          <ArrowLeftIcon size={16} /> Retour
        </button>
      </div>

      <div className="doc-grid" style={{ gap: 16 }}>
        {/* LEFT COLUMN */}
        <div className="min-w-0">
          {/* Header */}
          <div className="flex items-start gap-3">
            <div
              className="grid shrink-0 place-items-center rounded-2xl"
              style={{ width: 60, height: 60, background: C.pdfTint, color: C.pdf }}
            >
              <FileIcon size={28} strokeWidth={1.4} />
            </div>
            <div className="min-w-0">
              <h1
                className="font-bold leading-tight"
                style={{ margin: 0, fontSize: 22, color: C.ink }}
              >
                {title}
              </h1>
              <p style={{ margin: "4px 0 8px", fontSize: 12, color: C.muted }}>
                Mis à jour le : {updatedAt} • {size}
              </p>
              <div className="flex flex-wrap gap-1.5">
                {tags.map((t) => (
                  <span
                    key={t}
                    className="rounded-full px-2.5 py-0.5"
                    style={{ background: C.tint, color: C.accent, fontSize: 11, fontWeight: 500 }}
                  >
                    {t}
                  </span>
                ))}
              </div>
            </div>
          </div>

          {/* Tabs */}
          <div className="mt-4 flex gap-1" style={{ borderBottom: `1px solid ${C.border}` }}>
            {TABS.map((tab) => {
              const active = tab.id === activeTab;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className="doc-tab inline-flex items-center gap-2 px-3 py-2.5"
                  style={{
                    background: "none",
                    border: "none",
                    borderBottom: `2px solid ${active ? C.accent : "transparent"}`,
                    marginBottom: -1,
                    color: active ? C.accent : C.muted,
                    fontSize: 13,
                    fontWeight: 500,
                    cursor: "pointer",
                  }}
                >
                  <tab.Icon size={15} /> {tab.label}
                </button>
              );
            })}
          </div>

          {activeTab === "apercu" && (
            <>
              {/* Key information */}
              <section className="mt-4">
                <h2 style={sectionTitle}>
                  <ChecklistIcon size={16} style={{ color: C.muted }} /> Informations principales
                </h2>
                <div className="grid grid-cols-2 gap-x-4 gap-y-3">
                  {info.map((item) => (
                    <div key={item.label} className="flex gap-2">
                      <item.Icon size={16} style={{ color: C.muted, marginTop: 2 }} />
                      <div>
                        <div style={{ fontSize: 11, color: C.muted }}>{item.label}</div>
                        <div style={{ fontSize: 12, fontWeight: 500, color: C.ink, marginTop: 1 }}>
                          {item.value}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </section>

              {/* Content preview */}
              <section className="mt-4">
                <h2 style={sectionTitle}>
                  <ListIcon size={16} style={{ color: C.muted }} /> Aperçu du contenu
                </h2>
                <div
                  className="rounded-xl p-4"
                  style={{ background: C.white, border: `1px solid ${C.border}` }}
                >
                  <p style={{ margin: 0, fontSize: 12, lineHeight: 1.6, color: C.body }}>
                    {contentPreview}
                    {expanded && contentDetail}
                  </p>
                  <button
                    type="button"
                    onClick={() => setExpanded((v) => !v)}
                    className="inline-flex items-center gap-1"
                    style={{
                      marginTop: 8,
                      padding: 0,
                      background: "none",
                      border: "none",
                      color: C.accent,
                      fontSize: 13,
                      fontWeight: 500,
                      cursor: "pointer",
                    }}
                  >
                    {expanded ? "Voir moins" : "Voir plus..."}
                    <ChevronDownIcon
                      size={14}
                      style={{ transform: expanded ? "rotate(180deg)" : "none", transition: "transform 150ms" }}
                    />
                  </button>
                </div>
              </section>
            </>
          )}

          {activeTab === "auteurs" && (
            <div
              className="mt-4 flex flex-col gap-3 rounded-2xl p-3"
              style={{ background: C.white, border: `1px solid ${C.border}` }}
            >
              {people.map((p, index) => (
                <div key={index} className="flex items-center gap-3">
                  <span
                    className="grid shrink-0 place-items-center rounded-full"
                    style={{ width: 36, height: 36, background: C.tint, color: C.accent }}
                  >
                    <UserIcon size={16} />
                  </span>
                  <div className="min-w-0">
                    <div style={{ fontSize: 11, color: C.muted }}>{p.role}</div>
                    <div style={{ fontSize: 13, fontWeight: 500, color: C.ink, marginTop: 1 }}>
                      {p.name}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {activeTab === "meta" && (
            <div
              className="mt-5 grid grid-cols-2 gap-x-4 gap-y-3 rounded-2xl p-3"
              style={{ background: C.white, border: `1px solid ${C.border}` }}
            >
              {info.map((item) => (
                <div key={item.label}>
                  <div style={{ fontSize: 11, color: C.muted }}>{item.label}</div>
                  <div style={{ fontSize: 12, fontWeight: 500, color: C.ink, marginTop: 1 }}>{item.value}</div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* RIGHT COLUMN */}
        <div className="flex min-w-0 flex-col gap-4">
          {/* Preview card */}
          <div
            className="overflow-hidden rounded-2xl p-2.5"
            style={{ background: C.white, border: `1px solid ${C.border}` }}
          >
            <div
              className="relative grid place-items-center overflow-hidden rounded-xl"
              style={{
                height: 130,
                background: "linear-gradient(180deg, #eef0f6 0%, #e2e5ee 100%)",
              }}
            >
              <div
                style={{
                  width: 150,
                  height: 186,
                  background: C.white,
                  borderRadius: 6,
                  boxShadow: "0 8px 20px rgba(30, 27, 75, 0.12)",
                  padding: "18px 16px",
                  boxSizing: "border-box",
                }}
              >
                <div className="flex flex-col items-center gap-1">
                  <BuildingIcon size={22} style={{ color: C.accent }} />
                  <span style={{ fontSize: 10, fontWeight: 600, color: C.ink }}>Université</span>
                </div>
                <div style={{ marginTop: 14 }}>
                  {PREVIEW_LINES.map((w, i) => (
                    <div
                      key={i}
                      style={{
                        height: 4,
                        width: `${w}%`,
                        borderRadius: 2,
                        background: "#e3e0ef",
                        margin: "0 0 7px",
                      }}
                    />
                  ))}
                </div>
              </div>

              <div
                className="absolute inline-flex items-center gap-2 rounded-lg px-3 py-2"
                style={{
                  left: 12,
                  bottom: 12,
                  background: "rgba(40, 40, 60, 0.78)",
                  color: C.white,
                  fontSize: 12,
                  fontWeight: 500,
                }}
              >
                <span
                  className="grid place-items-center rounded"
                  style={{ width: 20, height: 20, background: C.white, color: C.pdf }}
                >
                  <FileIcon size={12} />
                </span>
                Aperçu du document
              </div>

              <button
                type="button"
                aria-label="Agrandir l'aperçu"
                className="doc-icon-btn absolute grid place-items-center rounded-lg"
                style={{
                  right: 12,
                  bottom: 12,
                  width: 30,
                  height: 30,
                  background: "rgba(255, 255, 255, 0.9)",
                  border: "none",
                  color: C.ink,
                  cursor: "pointer",
                }}
              >
                <ExpandIcon size={15} />
              </button>
            </div>
          </div>

          {/* Quick actions */}
          <div className="rounded-2xl p-3" style={{ background: C.white, border: `1px solid ${C.border}` }}>
            <div className="mb-3 flex items-center gap-1.5">
              <BoltIcon size={16} style={{ color: C.accent }} />
              <span style={{ fontSize: 13, fontWeight: 600, color: C.ink }}>Actions rapides</span>
            </div>

            <div className="flex flex-col gap-2">
              <button
                type="button"
                onClick={onDownload}
                className="doc-btn doc-btn-primary flex w-full items-center justify-center gap-1.5 rounded-xl"
                style={{
                  height: 34,
                  background: C.accent,
                  border: "none",
                  color: C.white,
                  fontSize: 12,
                  fontWeight: 500,
                  cursor: "pointer",
                }}
              >
                <DownloadIcon size={14} /> Télécharger
              </button>

              <button
                type="button"
                onClick={onView}
                className="doc-btn doc-btn-outline flex w-full items-center justify-center gap-1.5 rounded-xl"
                style={{
                  height: 34,
                  background: C.white,
                  border: `1px solid ${C.border}`,
                  color: C.ink,
                  fontSize: 12,
                  fontWeight: 500,
                  cursor: "pointer",
                }}
              >
                <EyeIcon size={14} /> Voir le doc
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
