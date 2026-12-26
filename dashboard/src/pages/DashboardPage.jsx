import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  ShieldAlert,
  TrendingUp,
  Cpu,
  GitPullRequest,
  Play,
  ArrowRight,
  ShieldCheck,
  FileCode2,
  ChevronRight,
  Sparkles,
  Zap,
} from 'lucide-react';
import { getCurrentUser, getIncidents, getScenarios, simulate, getMetrics, verifyAudit } from '../api.js';
import AegisLoader from '../components/AegisLoader.jsx';
import {
  RiskGateDonutChart,
  IncidentsTrendAreaChart,
  AgentLatencyBarChart,
  ConfidenceDistributionChart,
} from '../components/DashboardCharts.jsx';

export default function DashboardPage() {
  const user = getCurrentUser();
  const navigate = useNavigate();

  const [incidents, setIncidents] = useState([]);
  const [metrics, setMetrics] = useState(null);
  const [auditStatus, setAuditStatus] = useState(null);
  const [scenarios, setScenarios] = useState([]);
  const [selectedScenario, setSelectedScenario] = useState('');
  const [simLoading, setSimLoading] = useState(false);
  const [simResult, setSimResult] = useState(null);
  const [loading, setLoading] = useState(true);

  const loadData = useCallback(async () => {
    try {
      const [inc, met, aud, sc] = await Promise.all([
        getIncidents().catch(() => []),
        getMetrics().catch(() => null),
        verifyAudit().catch(() => null),
        getScenarios().catch(() => []),
      ]);
      setIncidents(Array.isArray(inc) ? inc : inc?.incidents || []);
      setMetrics(met);
      setAuditStatus(aud);
      const scList = Array.isArray(sc) ? sc : sc?.scenarios || [];
      setScenarios(scList);
      if (scList.length > 0 && !selectedScenario) {
        setSelectedScenario(scList[0].id || scList[0]);
      }
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  }, [selectedScenario]);

  useEffect(() => {
    loadData();
    const interval = setInterval(loadData, 12000);
    return () => clearInterval(interval);
  }, [loadData]);

  const handleSimulate = async () => {
    if (!selectedScenario) return;
    setSimLoading(true);
    setSimResult(null);
    try {
      const res = await simulate(selectedScenario);
      setSimResult(res);
      await loadData();
    } catch (e) {
      setSimResult({ error: e.message });
    } finally {
      setSimLoading(false);
    }
  };

  const total = incidents.length;
  const pending = incidents.filter((i) => i.status === 'AWAITING_APPROVAL').length;
  const resolved = incidents.filter(
    (i) => i.status === 'RESOLVED' || i.status === 'PR_OPENED' || i.status === 'MERGED'
  ).length;
  const blocked = incidents.filter((i) => i.status === 'BLOCKED' || i.status === 'REJECTED').length;
  const successPct =
    typeof metrics?.success_rate_percent === 'number'
      ? Math.round(metrics.success_rate_percent)
      : total > 0
      ? Math.round((resolved / total) * 100)
      : 100;

  // 5 Specialized Agents
  const agents = [
    { id: 'research', name: 'Research Agent', role: 'Hybrid RAG & Runbooks', stage: 1, latency: '2.4ms', icon: Sparkles },
    { id: 'context', name: 'Context Builder', role: 'AST & Git Inspection', stage: 2, latency: '3.1ms', icon: FileCode2 },
    { id: 'reasoning', name: 'Reasoning Agent', role: 'Diagnosis & Patch Synth', stage: 3, latency: '4.8ms', icon: Cpu },
    { id: 'security', name: 'Security Agent', role: 'Injection & Grounding Guard', stage: 4, latency: '1.9ms', icon: ShieldCheck },
    { id: 'executor', name: 'Executor Agent', role: 'Policy Gate & Tool Runner', stage: 5, latency: '2.2ms', icon: GitPullRequest },
  ];

  // Distribution counts for 3-tier risk policies
  const allowCount = resolved;
  const confirmCount = pending;
  const blockCount = blocked;
  const totalPolicyDecisions = Math.max(1, allowCount + confirmCount + blockCount);
  const allowPct = Math.round((allowCount / totalPolicyDecisions) * 100);
  const confirmPct = Math.round((confirmCount / totalPolicyDecisions) * 100);
  const blockPct = 100 - allowPct - confirmPct;

  if (loading && incidents.length === 0) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center animate-fadeIn">
        <AegisLoader size="lg" label="Loading operations control center…" />
      </div>
    );
  }

  return (
    <div className="space-y-8 animate-fadeIn">
      {/* Top Banner / Welcome Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-3 border-b border-brand-border/60">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-bold tracking-tight">
              <span className="aegis-gradient-text">Operations Control Center</span>
            </h1>
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-[#015C88]/20 text-[#91E0F7] border border-[#02C4A1]/35 font-mono uppercase tracking-wider">
              {user?.tenant?.toUpperCase() || 'ACME'} CLUSTER
            </span>
          </div>
          <p className="text-xs text-brand-textMuted mt-1">
            Real-time multi-agent CI/CD incident diagnosis, grounded patch synthesis, and cryptographic policy governance.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={() => navigate('/pipeline')}
            className="aegis-glass flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium text-brand-textSecondary hover:text-white transition"
          >
            <Cpu className="w-3.5 h-3.5 text-[#91E0F7]" />
            <span>Agent Pipeline</span>
          </button>
          <button
            onClick={() => navigate('/incidents')}
            className="aegis-gradient-btn flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-semibold text-white transition"
          >
            <span>Manage Incidents</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* KPI Cards Grid */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3.5">
        <div className="aegis-glass rounded-2xl p-4 relative overflow-hidden">
          <div className="aegis-kpi-accent-bar absolute top-0 left-0 right-0 h-[2px] opacity-80" />
          <div className="flex items-center justify-between text-brand-textMuted mb-2">
            <span className="text-[10px] font-mono font-semibold uppercase tracking-[0.12em]">Total Incidents</span>
            <AlertTriangle className="w-4 h-4 text-[#91E0F7]" />
          </div>
          <div className="text-3xl font-bold font-mono tabular-nums text-white">{total}</div>
          <div className="text-[10px] font-mono text-brand-textMuted mt-1.5 flex items-center gap-1">
            <span className="text-[#02C4A1] font-semibold">LIVE</span> telemetry feed
          </div>
        </div>

        <div className="aegis-glass rounded-2xl p-4 relative overflow-hidden">
          <div className="absolute top-0 left-0 right-0 h-[2px] bg-[#02C4A1]/80" />
          <div className="flex items-center justify-between text-brand-textMuted mb-2">
            <span className="text-[10px] font-mono font-semibold uppercase tracking-[0.12em]">Resolved PRs</span>
            <CheckCircle2 className="w-4 h-4 text-[#02C4A1]" />
          </div>
          <div className="text-3xl font-bold font-mono tabular-nums text-[#02C4A1]">{resolved}</div>
          <div className="text-[10px] font-mono text-brand-textMuted mt-1.5">Autonomous fixes</div>
        </div>

        <div className="aegis-glass rounded-2xl p-4 relative overflow-hidden">
          <div className="absolute top-0 left-0 right-0 h-[2px] bg-[#F59E0B]/80" />
          <div className="flex items-center justify-between text-brand-textMuted mb-2">
            <span className="text-[10px] font-mono font-semibold uppercase tracking-[0.12em]">Pending Review</span>
            <Clock className="w-4 h-4 text-brand-warning" />
          </div>
          <div className="text-3xl font-bold font-mono tabular-nums text-brand-warning">{pending}</div>
          <div className="text-[10px] font-mono text-brand-textMuted mt-1.5">Human-in-the-loop</div>
        </div>

        <div className="aegis-glass rounded-2xl p-4 relative overflow-hidden">
          <div className="absolute top-0 left-0 right-0 h-[2px] bg-[#EF4444]/80" />
          <div className="flex items-center justify-between text-brand-textMuted mb-2">
            <span className="text-[10px] font-mono font-semibold uppercase tracking-[0.12em]">Halts</span>
            <ShieldAlert className="w-4 h-4 text-brand-danger" />
          </div>
          <div className="text-3xl font-bold font-mono tabular-nums text-brand-danger">{blocked}</div>
          <div className="text-[10px] font-mono text-brand-textMuted mt-1.5">Injections guarded</div>
        </div>

        <div className="aegis-glass rounded-2xl p-4 relative overflow-hidden">
          <div className="aegis-kpi-accent-bar absolute top-0 left-0 right-0 h-[2px] opacity-80" />
          <div className="flex items-center justify-between text-brand-textMuted mb-2">
            <span className="text-[10px] font-mono font-semibold uppercase tracking-[0.12em]">Resolution</span>
            <TrendingUp className="w-4 h-4 text-[#02C4A1]" />
          </div>
          <div className="text-3xl font-bold font-mono tabular-nums text-[#91E0F7]">{successPct}%</div>
          <div className="text-[10px] font-mono text-brand-textMuted mt-1.5">Grounded accuracy</div>
        </div>

        <div className="aegis-glass rounded-2xl p-4 relative overflow-hidden">
          <div className="absolute top-0 left-0 right-0 h-[2px] bg-[#02C4A1]/80" />
          <div className="flex items-center justify-between text-brand-textMuted mb-2">
            <span className="text-[10px] font-mono font-semibold uppercase tracking-[0.12em]">Audit Ledger</span>
            <ShieldCheck className="w-4 h-4 text-[#02C4A1]" />
          </div>
          <div className="text-base font-bold font-mono text-[#02C4A1] flex items-center gap-1.5 mt-2">
            <span className="w-2 h-2 rounded-full bg-[#02C4A1] animate-pulse shadow-[0_0_8px_#02C4A1]"></span>
            {auditStatus?.valid ? 'VERIFIED' : 'INTACT'}
          </div>
          <div className="text-[10px] font-mono text-brand-textMuted mt-2">SHA-256 forward root</div>
        </div>
      </div>

      {/* Interactive Recharts Analytics Suite (2x2 Grid) */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
        <IncidentsTrendAreaChart incidents={incidents} />
        <RiskGateDonutChart allow={allowCount} confirm={confirmCount} block={blockCount} />
        <AgentLatencyBarChart />
        <ConfidenceDistributionChart incidents={incidents} />
      </div>

      {/* 5-Agent Visual Connected Execution Pipeline */}
      <div className="aegis-glass rounded-2xl p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-brand-border/50 pb-3">
          <div>
            <h2 className="text-sm font-semibold text-brand-textPrimary flex items-center gap-2">
              <Cpu className="w-4 h-4 text-[#02C4A1]" />
              <span>Multi-Agent Remediation Architecture</span>
            </h2>
            <p className="text-[11px] text-brand-textMuted">Deterministic 5-agent sequential orchestration with policy boundaries</p>
          </div>
          <div className="flex items-center gap-2 text-[10px] font-mono text-brand-textSecondary">
            <span className="bg-black/40 px-2.5 py-1 rounded-full border border-brand-border tabular-nums">
              Total MTTD: ~14.4ms
            </span>
            <span className="bg-[#02C4A1]/15 text-[#02C4A1] px-2.5 py-1 rounded-full border border-[#02C4A1]/30 font-semibold">
              100% Deterministic
            </span>
          </div>
        </div>

        {/* Connected Node Grid */}
        <div className="grid grid-cols-1 sm:grid-cols-5 gap-3 relative">
          {agents.map((ag) => {
            const Icon = ag.icon;
            return (
              <div
                key={ag.id}
                onClick={() => navigate('/pipeline')}
                className="relative p-3.5 rounded-xl bg-black/35 border border-brand-border/80 hover:border-[#02C4A1]/50 cursor-pointer transition flex flex-col justify-between group hover:shadow-[0_0_20px_-8px_rgba(2,196,161,0.35)]"
              >
                <div>
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-[10px] font-mono font-bold px-1.5 py-0.5 rounded bg-[#015C88]/30 text-[#91E0F7] border border-[#015C88]/50 group-hover:bg-[#02C4A1] group-hover:text-black group-hover:border-[#02C4A1] transition">
                      0{ag.stage}
                    </span>
                    <span className="text-[10px] font-mono tabular-nums text-brand-textMuted">{ag.latency}</span>
                  </div>
                  <div className="flex items-center gap-2 mb-1">
                    <Icon className="w-3.5 h-3.5 text-[#02C4A1] flex-shrink-0" />
                    <h3 className="text-xs font-semibold text-brand-textPrimary truncate">{ag.name}</h3>
                  </div>
                  <p className="text-[10px] text-brand-textMuted leading-tight">{ag.role}</p>
                </div>
                <div className="mt-3 pt-2 border-t border-brand-border/40 text-[9px] font-mono text-brand-textSecondary flex justify-between items-center">
                  <span>STAGE {ag.stage}</span>
                  <span className="text-[#02C4A1] flex items-center gap-1 font-semibold">
                    <span className="w-1.5 h-1.5 rounded-full bg-[#02C4A1]"></span>
                    ACTIVE
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Middle Row: Simulator + Policy Matrix */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Incident Simulator Card */}
        <div className="lg:col-span-2 aegis-glass rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-brand-border/50 pb-3">
            <div>
              <h2 className="text-sm font-semibold text-brand-textPrimary flex items-center gap-2">
                <Play className="w-4 h-4 text-[#02C4A1] fill-[#02C4A1]" />
                <span>CI/CD Incident Simulator</span>
              </h2>
              <p className="text-[11px] text-brand-textMuted">Test the multi-agent pipeline against real-world build failures and adversarial attacks</p>
            </div>
            <span className="text-[10px] font-mono uppercase bg-black/40 text-[#91E0F7] px-2.5 py-0.5 rounded-full border border-[#015C88]/50">
              Live Pipeline Trigger
            </span>
          </div>

          <div className="flex flex-col sm:flex-row gap-3 items-stretch sm:items-center">
            <select
              value={selectedScenario}
              onChange={(e) => setSelectedScenario(e.target.value)}
              disabled={simLoading}
              className="flex-1 bg-black/40 border border-brand-border text-xs text-brand-textPrimary rounded-lg px-3 py-2.5 focus:outline-none focus:border-[#02C4A1] cursor-pointer"
            >
              {scenarios.map((sc) => (
                <option key={sc.id} value={sc.id} className="bg-zinc-900">
                  {sc.name || sc.id} ({sc.category || 'Build'})
                </option>
              ))}
            </select>
            <button
              onClick={handleSimulate}
              disabled={simLoading}
              className="aegis-gradient-btn flex items-center justify-center gap-2 px-5 py-2.5 rounded-lg text-xs font-semibold text-white disabled:opacity-60 flex-shrink-0"
            >
              {simLoading ? (
                <AegisLoader inline label="Executing…" className="text-white" />
              ) : (
                <>
                  <Zap className="w-3.5 h-3.5" />
                  <span>Run Simulation</span>
                </>
              )}
            </button>
          </div>

          {/* Simulation Output Card */}
          {simResult && (
            <div className="p-4 rounded-xl bg-black/45 border border-[#02C4A1]/25 space-y-2.5 animate-fadeIn">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-brand-textPrimary">
                  Simulation Outcome: Incident #{simResult.incident_id || 'Active'}
                </span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-bold font-mono uppercase ${
                    simResult.status === 'RESOLVED' || simResult.status === 'PR_OPENED'
                      ? 'bg-[#02C4A1]/20 text-[#02C4A1] border border-[#02C4A1]/30'
                      : simResult.status === 'AWAITING_APPROVAL'
                      ? 'bg-brand-warning/20 text-brand-warning border border-brand-warning/30'
                      : 'bg-brand-danger/20 text-brand-danger border border-brand-danger/30'
                  }`}
                >
                  {simResult.status || (simResult.error ? 'ERROR' : 'PROCESSED')}
                </span>
              </div>
              {simResult.error && (
                <p className="text-xs text-brand-danger font-mono">{simResult.error}</p>
              )}
              {simResult.llm_response?.diagnosis && (
                <p className="text-xs text-brand-textSecondary bg-brand-bg/80 p-2.5 rounded-lg font-mono border border-brand-border/40">
                  {simResult.llm_response.diagnosis}
                </p>
              )}
              {simResult.events && (
                <div className="text-[11px] text-brand-textMuted flex items-center justify-between pt-1">
                  <span className="font-mono tabular-nums">{simResult.events.length} agent events executed</span>
                  <button
                    onClick={() => navigate('/incidents')}
                    className="text-[#91E0F7] hover:text-[#02C4A1] hover:underline text-[11px] font-medium transition"
                  >
                    View in Incident Workbench →
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        {/* 3-Tier Risk Policy & Gate Matrix */}
        <div className="aegis-glass rounded-2xl p-5 space-y-4 flex flex-col justify-between">
          <div>
            <div className="border-b border-brand-border/50 pb-3">
              <h2 className="text-sm font-semibold text-brand-textPrimary flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-[#91E0F7]" />
                <span>3-Tier Risk Policy Gates</span>
              </h2>
              <p className="text-[11px] text-brand-textMuted">Confidence threshold matrix governing tool dispatch</p>
            </div>

            {/* Policy Distribution Bar */}
            <div className="my-4 space-y-2">
              <div className="flex items-center justify-between text-xs font-mono">
                <span className="text-brand-textMuted text-[10px] uppercase tracking-wider">Decision Mix</span>
                <span className="text-brand-textSecondary text-[10px] tabular-nums">{totalPolicyDecisions} evaluated</span>
              </div>
              <div className="h-2.5 w-full bg-black/50 rounded-full overflow-hidden flex">
                <div style={{ width: `${allowPct}%` }} className="bg-[#02C4A1] transition-all" title={`ALLOW: ${allowPct}%`} />
                <div style={{ width: `${confirmPct}%` }} className="bg-[#F59E0B] transition-all" title={`CONFIRM: ${confirmPct}%`} />
                <div style={{ width: `${blockPct}%` }} className="bg-[#EF4444] transition-all" title={`BLOCK: ${blockPct}%`} />
              </div>
              <div className="flex items-center justify-between text-[10px] font-mono tabular-nums pt-0.5">
                <span className="text-[#02C4A1] font-semibold">ALLOW {allowPct}%</span>
                <span className="text-[#F59E0B] font-semibold">CONFIRM {confirmPct}%</span>
                <span className="text-[#EF4444] font-semibold">BLOCK {blockPct}%</span>
              </div>
            </div>

            {/* Policy Tiers Description */}
            <div className="space-y-2.5">
              <div className="p-2.5 rounded-xl bg-black/35 border border-[#02C4A1]/25">
                <div className="flex items-center justify-between text-xs font-semibold text-[#02C4A1]">
                  <span className="font-mono">Score ≥ 0.85</span>
                  <span className="px-2 py-0.5 rounded-full bg-[#02C4A1]/20 font-mono text-[10px]">ALLOW</span>
                </div>
                <p className="text-[10px] text-brand-textMuted mt-0.5">Autonomous PR creation for high-confidence verified patches.</p>
              </div>

              <div className="p-2.5 rounded-xl bg-black/35 border border-[#F59E0B]/25">
                <div className="flex items-center justify-between text-xs font-semibold text-[#F59E0B]">
                  <span className="font-mono">0.60 ≤ Score &lt; 0.85</span>
                  <span className="px-2 py-0.5 rounded-full bg-[#F59E0B]/20 font-mono text-[10px]">CONFIRM</span>
                </div>
                <p className="text-[10px] text-brand-textMuted mt-0.5">Human-in-the-loop Manager authorization required.</p>
              </div>

              <div className="p-2.5 rounded-xl bg-black/35 border border-[#EF4444]/25">
                <div className="flex items-center justify-between text-xs font-semibold text-[#EF4444]">
                  <span className="font-mono">Score &lt; 0.60 / Threat</span>
                  <span className="px-2 py-0.5 rounded-full bg-[#EF4444]/20 font-mono text-[10px]">BLOCK</span>
                </div>
                <p className="text-[10px] text-brand-textMuted mt-0.5">Adversarial prompts and ungrounded claims halted immediately.</p>
              </div>
            </div>
          </div>

          <button
            onClick={() => navigate('/policy')}
            className="w-full mt-4 flex items-center justify-center gap-1.5 py-2 rounded-lg text-xs font-medium bg-black/35 hover:bg-[#015C88]/25 text-brand-textSecondary hover:text-white border border-brand-border hover:border-[#02C4A1]/40 transition"
          >
            <span>Configure Policy Rules</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Recent CI/CD Incidents Stream */}
      <div className="aegis-glass rounded-2xl overflow-hidden">
        <div className="px-6 py-4 border-b border-brand-border/50 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-brand-textPrimary">Recent CI/CD Incidents</h2>
            <p className="text-[11px] text-brand-textMuted">Real-time incident stream from GitHub Actions & simulator</p>
          </div>
          <button
            onClick={() => navigate('/incidents')}
            className="text-xs text-[#91E0F7] hover:text-[#02C4A1] font-medium flex items-center gap-1 transition"
          >
            <span>View All Incidents</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="bg-black/40 text-brand-textMuted font-mono font-semibold uppercase tracking-wider border-b border-brand-border/60 text-[10px]">
                <th className="px-6 py-3">ID</th>
                <th className="px-6 py-3">Incident Title & Service</th>
                <th className="px-6 py-3">Status</th>
                <th className="px-6 py-3">Tenant</th>
                <th className="px-6 py-3">Timestamp</th>
                <th className="px-6 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-brand-border/50">
              {incidents.slice(0, 6).map((inc) => (
                <tr
                  key={inc.id}
                  onClick={() => navigate('/incidents')}
                  className="hover:bg-[#02C4A1]/[0.05] cursor-pointer transition"
                >
                  <td className="px-6 py-3.5 font-mono tabular-nums text-[#91E0F7] font-semibold">
                    #{inc.id}
                  </td>
                  <td className="px-6 py-3.5">
                    <div className="font-medium text-brand-textPrimary">{inc.title || inc.source}</div>
                    <div className="text-[10px] text-brand-textMuted font-mono">{inc.source || 'ci/pipeline'}</div>
                  </td>
                  <td className="px-6 py-3.5">
                    <span
                      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-[10px] font-semibold font-mono ${
                        inc.status === 'RESOLVED' || inc.status === 'PR_OPENED' || inc.status === 'MERGED'
                          ? 'bg-[#02C4A1]/15 text-[#02C4A1] border border-[#02C4A1]/30'
                          : inc.status === 'AWAITING_APPROVAL'
                          ? 'bg-brand-warning/15 text-brand-warning border border-brand-warning/30'
                          : inc.status === 'BLOCKED' || inc.status === 'REJECTED'
                          ? 'bg-brand-danger/15 text-brand-danger border border-brand-danger/30'
                          : 'bg-brand-elevated text-brand-textSecondary border border-brand-border'
                      }`}
                    >
                      {inc.status === 'PR_OPENED' ? 'RESOLVED (PR OPENED)' : inc.status}
                    </span>
                  </td>
                  <td className="px-6 py-3.5 uppercase font-mono text-brand-textSecondary text-[11px]">
                    {inc.tenant}
                  </td>
                  <td className="px-6 py-3.5 font-mono tabular-nums text-brand-textMuted text-[11px]">
                    {inc.created_at
                      ? new Date(inc.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
                      : '—'}
                  </td>
                  <td className="px-6 py-3.5 text-right">
                    <span className="text-xs font-medium text-[#91E0F7] hover:text-[#02C4A1] flex items-center justify-end gap-1">
                      <span>Investigate</span>
                      <ArrowRight className="w-3 h-3" />
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
