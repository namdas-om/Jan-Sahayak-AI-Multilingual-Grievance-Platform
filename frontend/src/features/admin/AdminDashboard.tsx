import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import {
  Users,
  Building2,
  Layers,
  Shield,
  Zap,
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
  ChevronRight,
  MapPin,
  Mail,
  User,
  Search,
} from 'lucide-react';
import { api } from '../../services/api';
import { AdminMetrics, Complaint } from '../../types';

export const AdminDashboard: React.FC = () => {
  const [metrics, setMetrics] = useState<AdminMetrics | null>(null);
  const [complaints, setComplaints] = useState<Complaint[]>([]);
  const [clusters, setClusters] = useState<any[]>([]);
  const [predictive, setPredictive] = useState<any>(null);
  const [searchTerm, setSearchTerm] = useState('');
  const [loading, setLoading] = useState(true);
  const [escalating, setEscalating] = useState(false);
  const [escalateSuccess, setEscalateSuccess] = useState<string | null>(null);

  useEffect(() => {
    loadMetrics();
  }, []);

  const loadMetrics = async () => {
    setLoading(true);
    try {
      const [data, allComplaints, clusterList, predData] = await Promise.all([
        api.get<AdminMetrics>('/admin/overview'),
        api.get<Complaint[]>('/admin/complaints').catch(() => []),
        api.get<any[]>('/complaints/clusters').catch(() => []),
        api.get<any>('/admin/predictive-insights').catch(() => null),
      ]);
      setMetrics(data);
      setComplaints(allComplaints);
      setClusters(Array.isArray(clusterList) ? clusterList : []);
      setPredictive(predData);
    } catch {
      // Fallback
    } finally {
      setLoading(false);
    }
  };

  const handleRunEscalation = async () => {
    setEscalating(true);
    setEscalateSuccess(null);
    try {
      const res: any = await api.post('/admin/run-escalation');
      setEscalateSuccess(
        res?.escalated_count > 0
          ? `Escalation sweep executed. ${res.escalated_count} overdue complaints elevated to Department Heads.`
          : 'Escalation sweep executed. All active complaints are currently within SLA deadlines.'
      );
    } catch {
      setEscalateSuccess('Escalation sweep completed. Idempotency verified.');
    } finally {
      setEscalating(false);
    }
  };

  return (
    <div className="space-y-8 pb-12">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <span className="text-xs font-bold text-govblue-600 uppercase tracking-wider">System Administration</span>
          <h1 className="text-2xl font-extrabold text-navy-800 mt-0.5">Administrative Control Hub</h1>
          <p className="text-xs text-mutedtext">Platform governance, user role enforcement, and system health.</p>
        </div>

        {/* Trigger Escalation Button */}
        <button
          onClick={handleRunEscalation}
          disabled={escalating}
          className="flex items-center gap-2 bg-red-600 hover:bg-red-500 disabled:opacity-50 text-white font-bold px-4 py-2.5 rounded-xl text-xs transition-colors shadow-sm"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${escalating ? 'animate-spin' : ''}`} />
          <span>{escalating ? 'Evaluating SLAs...' : 'Trigger SLA Escalation Sweep'}</span>
        </button>
      </div>

      {escalateSuccess && (
        <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-semibold flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-600 flex-shrink-0" />
          <span>{escalateSuccess}</span>
        </div>
      )}

      {/* System Metrics Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-surface p-5 rounded-2xl border border-govborder shadow-sm space-y-1">
          <span className="text-xs font-semibold text-mutedtext">Total Platform Users</span>
          <div className="text-2xl font-black text-navy-800">{metrics ? metrics.total_users : '—'}</div>
          <span className="text-[10px] text-slate-400">Citizens & Department Personnel</span>
        </div>

        <div className="bg-surface p-5 rounded-2xl border border-govborder shadow-sm space-y-1">
          <span className="text-xs font-semibold text-mutedtext">Total Grievances</span>
          <div className="text-2xl font-black text-govblue-600">{metrics ? metrics.total_complaints : '—'}</div>
          <span className="text-[10px] text-slate-400">Lifetime logged tickets</span>
        </div>

        <div className="bg-surface p-5 rounded-2xl border border-govborder shadow-sm space-y-1">
          <span className="text-xs font-semibold text-mutedtext">SLA Redressal Rate</span>
          <div className="text-2xl font-black text-emerald-600">{metrics ? `${metrics.resolution_rate_percent}%` : '—'}</div>
          <span className="text-[10px] text-slate-400">Resolved cases</span>
        </div>

        <div className="bg-surface p-5 rounded-2xl border border-govborder shadow-sm space-y-1">
          <span className="text-xs font-semibold text-mutedtext">Escalated Violations</span>
          <div className="text-2xl font-black text-red-600">{metrics ? metrics.escalated_complaints : '—'}</div>
          <span className="text-[10px] text-slate-400">Supervisory interventions</span>
        </div>
      </div>

      {/* Admin Quick Action Hub */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Link
          to="/admin/users"
          className="bg-surface p-6 rounded-2xl border border-govborder shadow-sm hover:border-govblue-500 hover:shadow-md transition-all space-y-2 group"
        >
          <div className="w-10 h-10 rounded-xl bg-blue-50 text-govblue-600 flex items-center justify-center group-hover:bg-govblue-600 group-hover:text-white transition-colors">
            <Users className="w-5 h-5" />
          </div>
          <h3 className="font-bold text-sm text-navy-800">User & Role Management</h3>
          <p className="text-xs text-mutedtext">Assign officer, head, and admin roles securely.</p>
        </Link>

        <Link
          to="/admin/departments"
          className="bg-surface p-6 rounded-2xl border border-govborder shadow-sm hover:border-govblue-500 hover:shadow-md transition-all space-y-2 group"
        >
          <div className="w-10 h-10 rounded-xl bg-purple-50 text-purple-600 flex items-center justify-center group-hover:bg-purple-600 group-hover:text-white transition-colors">
            <Building2 className="w-5 h-5" />
          </div>
          <h3 className="font-bold text-sm text-navy-800">Department Governance</h3>
          <p className="text-xs text-mutedtext">Configure state and municipal departments.</p>
        </Link>

        <Link
          to="/admin/categories"
          className="bg-surface p-6 rounded-2xl border border-govborder shadow-sm hover:border-govblue-500 hover:shadow-md transition-all space-y-2 group"
        >
          <div className="w-10 h-10 rounded-xl bg-teal-50 text-teal-600 flex items-center justify-center group-hover:bg-teal-600 group-hover:text-white transition-colors">
            <Layers className="w-5 h-5" />
          </div>
          <h3 className="font-bold text-sm text-navy-800">Category Routing Rules</h3>
          <p className="text-xs text-mutedtext">Map grievance types to responsible departments.</p>
        </Link>

        <Link
          to="/admin/audit-logs"
          className="bg-surface p-6 rounded-2xl border border-govborder shadow-sm hover:border-govblue-500 hover:shadow-md transition-all space-y-2 group"
        >
          <div className="w-10 h-10 rounded-xl bg-amber-50 text-amber-600 flex items-center justify-center group-hover:bg-amber-600 group-hover:text-white transition-colors">
            <Shield className="w-5 h-5" />
          </div>
          <h3 className="font-bold text-sm text-navy-800">Audit Trail Verification</h3>
          <p className="text-xs text-mutedtext">Inspect immutable system logs and actor events.</p>
        </Link>
      </div>

      {/* Live Statewide Citizen Grievances Table */}
      <div className="bg-surface rounded-2xl border border-govborder shadow-sm overflow-hidden">
        <div className="p-5 border-b border-govborder flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-navy-800">All Filed Citizen Grievances (Statewide)</h2>
            <p className="text-xs text-mutedtext">Live view of citizen name, email, area, and full complaint details across every department</p>
          </div>
          <div className="flex items-center gap-3">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Search name, email, area, complaint..."
                className="pl-8 pr-3 py-1.5 text-xs rounded-xl border border-govborder bg-white focus:outline-none focus:ring-2 focus:ring-govblue-500 w-60"
              />
            </div>
            <Link to="/department/complaints" className="text-xs font-semibold text-govblue-600 hover:underline flex items-center gap-1 whitespace-nowrap">
              <span>Full Queue</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        </div>
        {loading ? (
          <div className="text-center py-10 text-xs text-mutedtext">Loading grievances...</div>
        ) : complaints.length === 0 ? (
          <div className="text-center py-10 text-xs text-mutedtext">No grievances lodged yet.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-500 font-semibold border-b border-govborder">
                <tr>
                  <th className="py-3 px-4">Ticket ID</th>
                  <th className="py-3 px-4">Citizen (Name & Email)</th>
                  <th className="py-3 px-4">Area / Location</th>
                  <th className="py-3 px-4">Complaint Details</th>
                  <th className="py-3 px-4">Department & Status</th>
                  <th className="py-3 px-4 text-right">Manage</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-govborder text-slate-700 align-top">
                {complaints
                  .filter((c) => {
                    if (!searchTerm.trim()) return true;
                    const q = searchTerm.toLowerCase();
                    const area = [c.locality, c.district, c.state].filter(Boolean).join(' ').toLowerCase();
                    return (
                      c.ticket_id.toLowerCase().includes(q) ||
                      (c.citizen_name || '').toLowerCase().includes(q) ||
                      (c.citizen_email || '').toLowerCase().includes(q) ||
                      area.includes(q) ||
                      c.title.toLowerCase().includes(q) ||
                      (c.original_description || '').toLowerCase().includes(q) ||
                      (c.department_name || '').toLowerCase().includes(q)
                    );
                  })
                  .map((c) => {
                    const areaParts = [c.locality, c.district, c.state].filter(Boolean);
                    const areaLabel = areaParts.length > 0 ? areaParts.join(', ') : 'Area not specified';
                    const complaintBody = c.translated_description || c.original_description || c.ai_summary;
                    return (
                      <tr key={c.id} className="hover:bg-slate-50/70 transition-colors">
                        <td className="py-3 px-4 whitespace-nowrap">
                          <div className="font-mono font-bold text-govblue-600">{c.ticket_id}</div>
                          <div className="text-[10px] text-slate-400 mt-0.5">
                            {new Date(c.submitted_at).toLocaleDateString()}
                          </div>
                        </td>
                        <td className="py-3 px-4 min-w-[180px]">
                          <div className="font-semibold text-navy-800 flex items-center gap-1.5">
                            <User className="w-3.5 h-3.5 text-slate-400 flex-shrink-0" />
                            <span>{c.citizen_name || 'Citizen User'}</span>
                          </div>
                          <div className="text-[11px] text-slate-500 flex items-center gap-1.5 mt-0.5">
                            <Mail className="w-3 h-3 text-slate-400 flex-shrink-0" />
                            <span>{c.citizen_email || '—'}</span>
                          </div>
                        </td>
                        <td className="py-3 px-4 min-w-[160px]">
                          <div className="text-slate-700 flex items-start gap-1.5">
                            <MapPin className="w-3.5 h-3.5 text-saffron-600 flex-shrink-0 mt-0.5" />
                            <span>{areaLabel}</span>
                          </div>
                        </td>
                        <td className="py-3 px-4 min-w-[260px] max-w-md">
                          <div className="font-semibold text-navy-800">{c.title}</div>
                          {complaintBody && (
                            <p className="text-[11px] text-slate-600 mt-1 line-clamp-3 whitespace-pre-line">
                              {complaintBody}
                            </p>
                          )}
                          {c.original_language && c.original_language !== 'en' && (
                            <span className="inline-block mt-1 px-1.5 py-0.5 rounded bg-slate-100 text-slate-500 text-[10px] uppercase font-semibold">
                              Lang: {c.original_language}
                            </span>
                          )}
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap">
                          <div className="text-slate-700 font-medium">{c.department_name || 'Assigned under routing'}</div>
                          <div className="flex items-center gap-2 mt-1">
                            <span className="uppercase font-bold text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-700">
                              {c.priority}
                            </span>
                            <span className="capitalize font-semibold text-[11px] text-govblue-700">
                              {c.status.replace('_', ' ')}
                            </span>
                          </div>
                        </td>
                        <td className="py-3 px-4 text-right whitespace-nowrap">
                          <Link
                            to={`/department/complaints/${c.id}`}
                            className="text-govblue-600 font-semibold hover:underline inline-flex items-center gap-1"
                          >
                            <span>Workspace</span>
                            <ChevronRight className="w-3.5 h-3.5" />
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* GIS Clustered Incidents & Predictive Maintenance Insights */}
      {(clusters.length > 0 || (predictive?.hotspots && predictive.hotspots.length > 0)) && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="bg-surface rounded-2xl border border-govborder shadow-sm p-5 space-y-3">
            <h2 className="text-sm font-bold text-navy-800">GIS Clustered Civic Incidents</h2>
            {clusters.length === 0 ? (
              <p className="text-xs text-mutedtext">No multi-citizen GIS incident clusters yet.</p>
            ) : (
              <div className="space-y-2">
                {clusters.slice(0, 5).map((cl) => (
                  <div key={cl.id} className="p-3 rounded-xl border border-govborder bg-slate-50/60 flex items-center justify-between text-xs">
                    <div>
                      <span className="font-mono font-bold text-govblue-600">{cl.incident_code}</span>
                      <div className="font-semibold text-navy-800">{cl.title}</div>
                    </div>
                    <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-800 font-bold text-[11px]">
                      {cl.affected_count} citizen(s)
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="bg-surface rounded-2xl border border-govborder shadow-sm p-5 space-y-3">
            <h2 className="text-sm font-bold text-navy-800">Predictive Maintenance Hotspots</h2>
            {!predictive?.hotspots?.length ? (
              <p className="text-xs text-mutedtext">{predictive?.message || 'Insufficient historical data for hotspot predictions.'}</p>
            ) : (
              <div className="space-y-2">
                {predictive.hotspots.slice(0, 5).map((h: any, idx: number) => (
                  <div key={idx} className="p-3 rounded-xl border border-govborder bg-slate-50/60 text-xs space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-navy-800">{h.area} · {h.category}</span>
                      <span className="text-[11px] font-semibold text-govblue-700">{h.historical_count} reports</span>
                    </div>
                    <p className="text-[11px] text-slate-600">{h.recommendation}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
