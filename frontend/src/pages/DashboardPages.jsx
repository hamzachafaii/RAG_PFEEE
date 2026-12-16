import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowRight,
  CheckCircle,
  Clock,
  FileText,
  LayoutDashboard,
  Users,
} from "lucide-react";
import { listDocuments, listUsers } from "../api/client";
import { useAuth } from "../context/AuthContext";
import AdminShell from "../components/AdminShell";
import WelcomeBanner from "../components/WelcomeBanner";
import { Spinner } from "../components/ui";
import { STATUS_LABELS, STATUS_STYLES } from "../constants";
import heroImage from "../assets/hero-campus.jpg";

const TONES = {
  indigo: "bg-indigo-50 text-indigo-700 ring-indigo-100",
  emerald: "bg-emerald-50 text-emerald-700 ring-emerald-100",
  amber: "bg-amber-50 text-amber-700 ring-amber-100",
  slate: "bg-slate-100 text-slate-700 ring-slate-200",
};

function StatCard({ icon: Icon, label, value, tone = "indigo" }) {
  return (
    <div className="rounded-xl bg-white p-4 ring-1 ring-slate-200">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
            {label}
          </p>
          <p className="mt-1 text-xl font-bold text-slate-900">{value}</p>
        </div>
        <span
          className={`flex h-8 w-8 items-center justify-center rounded-lg ring-1 ${TONES[tone]}`}
        >
          <Icon className="h-4 w-4" />
        </span>
      </div>
    </div>
  );
}

export default function DashboardPage({ onNavigate }) {
  const { token, user, logout } = useAuth();
  const navigate = useNavigate();

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [users, setUsers] = useState([]);
  const [documents, setDocuments] = useState([]);

  function handleUnauthorized(err) {
    if (err?.status !== 401) return false;
    logout();
    navigate("/login", { replace: true });
    return true;
  }

  useEffect(() => {
    let alive = true;
    setLoading(true);
    Promise.all([listUsers(token), listDocuments(token)])
      .then(([userRows, documentRows]) => {
        if (!alive) return;
        setUsers(userRows);
        setDocuments(documentRows);
        setError("");
      })
      .catch((err) => {
        if (!alive || handleUnauthorized(err)) return;
        setError(err.message || "Le chargement a échoué.");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const indexed = documents.filter(
    (document) => document.status === "indexed",
  ).length;
  const waiting = documents.filter(
    (document) =>
      document.status === "waiting" || document.status === "running",
  ).length;

  const needle = search.trim().toLowerCase();
  const visibleDocuments = (
    needle
      ? documents.filter((document) =>
          [document.name, document.author, document.encadrant, document.filiere]
            .filter(Boolean)
            .join(" ")
            .toLowerCase()
            .includes(needle),
        )
      : documents
  ).slice(0, 5);

  return (
    <AdminShell
      view="dashboard"
      onNavigate={onNavigate}
      title="Tableau de bord"
      subtitle="Vue d'ensemble de la plateforme documentaire"
      HeaderIcon={LayoutDashboard}
      plain
      error={error}
      onCloseError={() => setError("")}
      hero={
        <WelcomeBanner
          name={user?.name || "Mesned"}
          imageUrl={heroImage}
          subtitle="Vue d'ensemble de la plateforme documentaire : suivez les documents, les indexations et les utilisateurs."
          searchValue={search}
          onSearchChange={setSearch}
          searchPlaceholder="Rechercher un document, un auteur…"
        />
      }
      sidebarOpen={sidebarOpen}
      onOpenSidebar={() => setSidebarOpen(true)}
      onCloseSidebar={() => setSidebarOpen(false)}
    >
      {loading ? (
        <div className="flex items-center justify-center gap-2 rounded-xl bg-white px-4 py-14 text-[11px] text-slate-500 ring-1 ring-slate-200">
          <Spinner className="h-4 w-4 text-indigo-600" /> Chargement…
        </div>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatCard icon={Users} label="Utilisateurs" value={users.length} />
            <StatCard
              icon={FileText}
              label="Documents"
              value={documents.length}
              tone="slate"
            />
            <StatCard
              icon={CheckCircle}
              label="Indexés"
              value={indexed}
              tone="emerald"
            />
            <StatCard
              icon={Clock}
              label="En attente"
              value={waiting}
              tone="amber"
            />
          </div>

          <div className="grid grid-cols-1 gap-3">
            <div className="rounded-xl bg-white p-4 ring-1 ring-slate-200">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-xs font-semibold text-slate-900">
                    Derniers documents
                  </h2>
                  <p className="mt-0.5 text-[10px] text-slate-500">
                    Les mémoires les plus récemment ajoutés.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate("documents")}
                  className="flex items-center gap-1 text-[11px] font-medium text-indigo-600 hover:text-indigo-700"
                >
                  Tout voir <ArrowRight className="h-3 w-3" />
                </button>
              </div>

              {visibleDocuments.length === 0 ? (
                <p className="py-8 text-center text-[11px] text-slate-400">
                  {needle
                    ? "Aucun document ne correspond à cette recherche."
                    : "Aucun document pour le moment."}
                </p>
              ) : (
                <div className="mt-3 divide-y divide-slate-100">
                  {visibleDocuments.map((document) => (
                    <div
                      key={document.id}
                      className="flex items-center justify-between gap-3 py-2"
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        <FileText className="h-3.5 w-3.5 shrink-0 text-red-500" />
                        <div className="min-w-0">
                          <p className="truncate text-[11px] font-medium text-slate-800">
                            {document.name}
                          </p>
                          <p className="text-[10px] text-slate-500">
                            {document.filiere} · {document.encadrant}
                          </p>
                        </div>
                      </div>
                      <span
                        className={`inline-flex shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                          STATUS_STYLES[document.status] ??
                          STATUS_STYLES.waiting
                        }`}
                      >
                        {STATUS_LABELS[document.status] ?? document.status}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </AdminShell>
  );
}
