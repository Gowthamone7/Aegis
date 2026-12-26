import React, { useMemo } from 'react';
import {
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Tooltip,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  BarChart,
  Bar,
  ReferenceArea,
  ReferenceLine,
} from 'recharts';
import { ShieldCheck, TrendingUp, Cpu, Gauge } from 'lucide-react';

const PALETTE = {
  blue: '#015C88',
  teal: '#02C4A1',
  ice: '#91E0F7',
  amber: '#F59E0B',
  red: '#EF4444',
  grid: 'rgba(145, 224, 247, 0.08)',
  axis: '#71717A',
};

function GlassTooltip({ active, payload, label, suffix = '' }) {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div
      className="rounded-lg px-3 py-2 text-[11px] font-mono border border-[#91E0F7]/20 shadow-xl"
      style={{
        background: 'rgba(12, 14, 18, 0.94)',
        backdropFilter: 'blur(12px)',
      }}
    >
      {label !== undefined && (
        <div className="text-[#91E0F7] font-semibold mb-1">{label}</div>
      )}
      {payload.map((entry, idx) => (
        <div key={idx} className="flex items-center justify-between gap-4 text-zinc-200">
          <span className="flex items-center gap-1.5">
            <span
              className="w-2 h-2 rounded-full flex-shrink-0"
              style={{ backgroundColor: entry.color || entry.fill || PALETTE.teal }}
            />
            <span className="text-zinc-400">{entry.name}</span>
          </span>
          <span className="font-bold tabular-nums text-white">
            {entry.value}
            {suffix}
          </span>
        </div>
      ))}
    </div>
  );
}

function ChartCard({ icon: Icon, title, subtitle, badge, children }) {
  return (
    <div className="aegis-glass rounded-2xl p-5 flex flex-col gap-4">
      <div className="flex items-start justify-between gap-3 border-b border-brand-border/50 pb-3">
        <div>
          <h3 className="text-sm font-semibold text-brand-textPrimary flex items-center gap-2">
            <Icon className="w-4 h-4 text-[#02C4A1]" />
            <span>{title}</span>
          </h3>
          {subtitle && (
            <p className="text-[11px] text-brand-textMuted mt-0.5">{subtitle}</p>
          )}
        </div>
        {badge && (
          <span className="text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 rounded-full bg-[#015C88]/20 text-[#91E0F7] border border-[#015C88]/40 flex-shrink-0">
            {badge}
          </span>
        )}
      </div>
      {children}
    </div>
  );
}

/**
 * 1. Risk Gate Decisions (Donut / Pie Chart)
 * Breakdown of ALLOW (#02C4A1), CONFIRM (#F59E0B), BLOCK (#EF4444).
 */
export function RiskGateDonutChart({ allow = 0, confirm = 0, block = 0 }) {
  const hasReal = allow + confirm + block > 0;
  const data = useMemo(
    () =>
      hasReal
        ? [
            { name: 'ALLOW', value: allow, color: PALETTE.teal, desc: 'Score ≥ 0.85' },
            { name: 'CONFIRM', value: confirm, color: PALETTE.amber, desc: '0.60 – 0.85 HITL' },
            { name: 'BLOCK', value: block, color: PALETTE.red, desc: '< 0.60 / Threat' },
          ]
        : [
            { name: 'ALLOW', value: 14, color: PALETTE.teal, desc: 'Score ≥ 0.85' },
            { name: 'CONFIRM', value: 7, color: PALETTE.amber, desc: '0.60 – 0.85 HITL' },
            { name: 'BLOCK', value: 4, color: PALETTE.red, desc: '< 0.60 / Threat' },
          ],
    [allow, confirm, block, hasReal]
  );

  const total = data.reduce((sum, item) => sum + item.value, 0);

  return (
    <ChartCard
      icon={ShieldCheck}
      title="Risk Gate Decisions"
      subtitle="3-tier deterministic policy enforcement breakdown"
      badge={hasReal ? `${total} LIVE` : 'DEMO VIEW'}
    >
      <div className="grid grid-cols-1 sm:grid-cols-5 items-center gap-4">
        <div className="relative h-52 sm:col-span-3">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={data}
                dataKey="value"
                nameKey="name"
                cx="50%"
                cy="50%"
                innerRadius="58%"
                outerRadius="84%"
                paddingAngle={3}
                stroke="rgba(8,8,8,0.8)"
                strokeWidth={2}
              >
                {data.map((entry) => (
                  <Cell key={entry.name} fill={entry.color} />
                ))}
              </Pie>
              <Tooltip content={<GlassTooltip suffix=" inc" />} />
            </PieChart>
          </ResponsiveContainer>
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
            <span className="text-2xl font-bold tabular-nums text-white">{total}</span>
            <span className="text-[10px] font-mono uppercase tracking-widest text-zinc-400">
              Evaluated
            </span>
          </div>
        </div>

        <div className="sm:col-span-2 space-y-2.5">
          {data.map((entry) => {
            const pct = total > 0 ? Math.round((entry.value / total) * 100) : 0;
            return (
              <div
                key={entry.name}
                className="rounded-xl p-2.5 bg-black/30 border border-brand-border/60 flex items-center justify-between"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span
                      className="w-2.5 h-2.5 rounded-full flex-shrink-0"
                      style={{
                        backgroundColor: entry.color,
                        boxShadow: `0 0 8px ${entry.color}88`,
                      }}
                    />
                    <span className="text-xs font-mono font-bold text-white">{entry.name}</span>
                  </div>
                  <div className="text-[10px] font-mono text-zinc-500 pl-4.5 mt-0.5">
                    {entry.desc}
                  </div>
                </div>
                <div className="text-right tabular-nums">
                  <div className="text-sm font-bold text-white">{pct}%</div>
                  <div className="text-[10px] font-mono text-zinc-400">{entry.value}</div>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </ChartCard>
  );
}

/**
 * 2. Incidents & Auto-Remediations Trend (Area Chart)
 */
export function IncidentsTrendAreaChart({ incidents = [] }) {
  const { data, isDemo } = useMemo(() => {
    const days = [];
    const now = new Date();
    const bucketMap = new Map();

    for (let i = 6; i >= 0; i -= 1) {
      const d = new Date(now);
      d.setDate(now.getDate() - i);
      const key = d.toISOString().slice(0, 10);
      const label = d.toLocaleDateString('en-US', { weekday: 'short' });
      const entry = { key, day: label, detected: 0, remediated: 0 };
      days.push(entry);
      bucketMap.set(key, entry);
    }

    let matched = 0;
    incidents.forEach((inc) => {
      if (!inc?.created_at) return;
      const key = String(inc.created_at).slice(0, 10);
      const bucket = bucketMap.get(key);
      if (bucket) {
        matched += 1;
        bucket.detected += 1;
        if (['RESOLVED', 'PR_OPENED', 'MERGED'].includes(String(inc.status || '').toUpperCase())) {
          bucket.remediated += 1;
        }
      }
    });

    if (matched >= 3) {
      return { data: days, isDemo: false };
    }

    // Fallback demo curve when historical 7-day window has sparse rows
    const latestDetected = Math.max(4, incidents.length > 0 ? Math.min(incidents.length, 16) : 11);
    const latestRemediated = Math.max(
      2,
      Math.round(latestDetected * 0.72)
    );
    return {
      isDemo: true,
      data: [
        { day: 'Mon', detected: 5, remediated: 4 },
        { day: 'Tue', detected: 8, remediated: 6 },
        { day: 'Wed', detected: 6, remediated: 5 },
        { day: 'Thu', detected: 11, remediated: 8 },
        { day: 'Fri', detected: 9, remediated: 7 },
        { day: 'Sat', detected: 4, remediated: 3 },
        { day: 'Sun', detected: latestDetected, remediated: latestRemediated },
      ],
    };
  }, [incidents]);

  return (
    <ChartCard
      icon={TrendingUp}
      title="Incidents & Auto-Remediations Trend"
      subtitle="7-day detected CI/CD failures vs. automated patches & PRs"
      badge={isDemo ? 'DEMO VIEW' : '7-DAY LIVE'}
    >
      <div className="h-56 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 8, right: 12, left: -18, bottom: 0 }}>
            <defs>
              <linearGradient id="aegisDetectedFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor={PALETTE.ice} stopOpacity={0.35} />
                <stop offset="95%" stopColor={PALETTE.blue} stopOpacity={0.02} />
              </linearGradient>
              <linearGradient id="aegisRemediatedFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor={PALETTE.teal} stopOpacity={0.42} />
                <stop offset="95%" stopColor={PALETTE.teal} stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke={PALETTE.grid} strokeDasharray="3 3" vertical={false} />
            <XAxis
              dataKey="day"
              stroke={PALETTE.axis}
              tick={{ fill: '#A1A1AA', fontSize: 11, fontFamily: 'JetBrains Mono' }}
              tickLine={false}
              axisLine={false}
            />
            <YAxis
              stroke={PALETTE.axis}
              tick={{ fill: '#71717A', fontSize: 10, fontFamily: 'JetBrains Mono' }}
              tickLine={false}
              axisLine={false}
              allowDecimals={false}
            />
            <Tooltip content={<GlassTooltip />} />
            <Area
              type="monotone"
              dataKey="detected"
              name="Detected"
              stroke={PALETTE.ice}
              strokeWidth={2.2}
              fill="url(#aegisDetectedFill)"
              activeDot={{ r: 5, fill: PALETTE.ice, stroke: '#080808', strokeWidth: 2 }}
            />
            <Area
              type="monotone"
              dataKey="remediated"
              name="Auto-Remediated"
              stroke={PALETTE.teal}
              strokeWidth={2.2}
              fill="url(#aegisRemediatedFill)"
              activeDot={{ r: 5, fill: PALETTE.teal, stroke: '#080808', strokeWidth: 2 }}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <div className="flex items-center justify-end gap-5 text-[10px] font-mono text-zinc-400">
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-[#91E0F7]" />
          Detected Incidents
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-[#02C4A1]" />
          Auto-Remediated PRs
        </span>
      </div>
    </ChartCard>
  );
}

/**
 * 3. 5-Agent Pipeline Latency (Horizontal Bar Chart)
 */
export function AgentLatencyBarChart({ agentLatencies }) {
  const data = useMemo(
    () =>
      agentLatencies && agentLatencies.length > 0
        ? agentLatencies
        : [
            { agent: 'Triage', ms: 2.4, color: '#91E0F7' },
            { agent: 'Context', ms: 3.1, color: '#4AD3C5' },
            { agent: 'Reasoning', ms: 4.8, color: '#02C4A1' },
            { agent: 'Patch', ms: 1.9, color: '#0E90A0' },
            { agent: 'Governance', ms: 2.2, color: '#015C88' },
          ],
    [agentLatencies]
  );

  const totalMs = data.reduce((sum, item) => sum + item.ms, 0).toFixed(1);

  return (
    <ChartCard
      icon={Cpu}
      title="5-Agent Pipeline Latency"
      subtitle="Median execution time (ms) per deterministic stage"
      badge={`${totalMs}ms TOTAL`}
    >
      <div className="h-56 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={data}
            layout="vertical"
            margin={{ top: 4, right: 20, left: 8, bottom: 0 }}
          >
            <defs>
              <linearGradient id="aegisLatencyGrad" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor={PALETTE.blue} />
                <stop offset="55%" stopColor={PALETTE.teal} />
                <stop offset="100%" stopColor={PALETTE.ice} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke={PALETTE.grid} strokeDasharray="3 3" horizontal={false} />
            <XAxis
              type="number"
              unit="ms"
              stroke={PALETTE.axis}
              tick={{ fill: '#71717A', fontSize: 10, fontFamily: 'JetBrains Mono' }}
              tickLine={false}
              axisLine={false}
            />
            <YAxis
              type="category"
              dataKey="agent"
              width={82}
              stroke={PALETTE.axis}
              tick={{ fill: '#E4E4E7', fontSize: 11, fontFamily: 'JetBrains Mono' }}
              tickLine={false}
              axisLine={false}
            />
            <Tooltip content={<GlassTooltip suffix=" ms" />} cursor={{ fill: 'rgba(145,224,247,0.06)' }} />
            <Bar dataKey="ms" name="Latency" radius={[0, 8, 8, 0]} barSize={22}>
              {data.map((entry, idx) => (
                <Cell key={entry.agent} fill={entry.color || (idx % 2 === 0 ? PALETTE.teal : PALETTE.blue)} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  );
}

/**
 * 4. Confidence Score Distribution (Bar Chart / Histogram)
 * Highlights the [0.60, 0.85) Human-in-the-Loop approval band.
 */
export function ConfidenceDistributionChart({ incidents = [] }) {
  const { data, isDemo } = useMemo(() => {
    const bins = [
      { range: '0.00–0.20', min: 0.0, max: 0.2, count: 0, fill: PALETTE.red },
      { range: '0.20–0.40', min: 0.2, max: 0.4, count: 0, fill: PALETTE.red },
      { range: '0.40–0.60', min: 0.4, max: 0.6, count: 0, fill: '#F97316' },
      { range: '0.60–0.72', min: 0.6, max: 0.72, count: 0, fill: PALETTE.amber },
      { range: '0.72–0.85', min: 0.72, max: 0.85, count: 0, fill: PALETTE.amber },
      { range: '0.85–1.00', min: 0.85, max: 1.01, count: 0, fill: PALETTE.teal },
    ];

    let parsedCount = 0;
    incidents.forEach((inc) => {
      try {
        const res =
          typeof inc.result_json === 'string'
            ? JSON.parse(inc.result_json)
            : inc.result_json || {};
        const rawScore =
          res.top_score ?? res.confidence ?? res.llm_response?.confidence;
        if (typeof rawScore === 'number' && !Number.isNaN(rawScore)) {
          parsedCount += 1;
          const bin = bins.find((b) => rawScore >= b.min && rawScore < b.max) || bins[bins.length - 1];
          bin.count += 1;
        }
      } catch {
        // Ignore malformed result_json
      }
    });

    if (parsedCount >= 4) {
      return { data: bins, isDemo: false };
    }

    return {
      isDemo: true,
      data: [
        { range: '0.00–0.20', count: 2, fill: PALETTE.red },
        { range: '0.20–0.40', count: 1, fill: PALETTE.red },
        { range: '0.40–0.60', count: 3, fill: '#F97316' },
        { range: '0.60–0.72', count: 4, fill: PALETTE.amber },
        { range: '0.72–0.85', count: 6, fill: PALETTE.amber },
        { range: '0.85–1.00', count: 12, fill: PALETTE.teal },
      ],
    };
  }, [incidents]);

  return (
    <ChartCard
      icon={Gauge}
      title="Confidence Score Distribution"
      subtitle="Incidents relative to [0.60, 0.85) Human-in-the-Loop band"
      badge={isDemo ? 'DEMO VIEW' : 'LIVE SCORES'}
    >
      <div className="h-56 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 18, right: 12, left: -18, bottom: 0 }}>
            <CartesianGrid stroke={PALETTE.grid} strokeDasharray="3 3" vertical={false} />
            <ReferenceArea
              x1="0.60–0.72"
              x2="0.72–0.85"
              fill={PALETTE.amber}
              fillOpacity={0.10}
              strokeOpacity={0}
            />
            <XAxis
              dataKey="range"
              stroke={PALETTE.axis}
              tick={{ fill: '#A1A1AA', fontSize: 10, fontFamily: 'JetBrains Mono' }}
              tickLine={false}
              axisLine={false}
            />
            <YAxis
              stroke={PALETTE.axis}
              tick={{ fill: '#71717A', fontSize: 10, fontFamily: 'JetBrains Mono' }}
              tickLine={false}
              axisLine={false}
              allowDecimals={false}
            />
            <Tooltip content={<GlassTooltip suffix=" inc" />} cursor={{ fill: 'rgba(145,224,247,0.06)' }} />
            <ReferenceLine
              x="0.60–0.72"
              stroke={PALETTE.amber}
              strokeDasharray="4 4"
              strokeOpacity={0.7}
              label={{
                value: 'HITL ≥ 0.60',
                position: 'top',
                fill: PALETTE.amber,
                fontSize: 9,
                fontFamily: 'JetBrains Mono',
              }}
            />
            <ReferenceLine
              x="0.85–1.00"
              stroke={PALETTE.teal}
              strokeDasharray="4 4"
              strokeOpacity={0.7}
              label={{
                value: 'AUTO ≥ 0.85',
                position: 'top',
                fill: PALETTE.teal,
                fontSize: 9,
                fontFamily: 'JetBrains Mono',
              }}
            />
            <Bar dataKey="count" name="Incidents" radius={[6, 6, 0, 0]} barSize={32}>
              {data.map((entry) => (
                <Cell key={entry.range} fill={entry.fill} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div className="flex flex-wrap items-center justify-end gap-4 text-[10px] font-mono text-zinc-400">
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-sm bg-[#EF4444]" />
          BLOCK (&lt; 0.60)
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-sm bg-[#F59E0B]" />
          CONFIRM / HITL [0.60, 0.85)
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-sm bg-[#02C4A1]" />
          ALLOW (≥ 0.85)
        </span>
      </div>
    </ChartCard>
  );
}
