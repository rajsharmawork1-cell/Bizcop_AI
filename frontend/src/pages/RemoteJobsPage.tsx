import { useEffect, useState } from "react";
import { ExternalLink, RefreshCw, Search } from "lucide-react";
import { api, getErrorMessage } from "@/services/api";
import { useToast } from "@/hooks/useToast";
import { BackButton } from "@/components/BackButton";
import { Badge, Button, Card, PageSpinner } from "@/components/ui";

interface RemoteJob {
  id: string;
  title: string;
  company: string;
  location?: string | null;
  country?: string | null;
  employment_type: string;
  work_mode: string;
  category?: string | null;
  description?: string | null;
  source: string;
  source_url: string;
  salary_text?: string | null;
  tags: string[];
  posted_at: string;
}

export function RemoteJobsPage() {
  const { notify } = useToast();
  const [jobs, setJobs] = useState<RemoteJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [keyword, setKeyword] = useState("");
  const [country, setCountry] = useState("");
  const [employmentType, setEmploymentType] = useState("");

  const loadJobs = async () => {
    setLoading(true);
    try {
      const response = await api.get<RemoteJob[]>("/remote-jobs", {
        params: {
          keyword: keyword || undefined,
          country: country || undefined,
          employment_type: employmentType || undefined,
          work_mode: "remote",
          limit: 100,
        },
      });
      setJobs(response.data);
    } catch (error) {
      notify(getErrorMessage(error), "error");
    } finally {
      setLoading(false);
    }
  };

  const refreshJobs = async () => {
    setRefreshing(true);
    try {
      const response = await api.post<{ added: number; fetched: number }>("/remote-jobs/refresh");
      notify(`Fetched ${response.data.fetched} jobs; added ${response.data.added} new listings`, "success");
      await loadJobs();
    } catch (error) {
      notify(getErrorMessage(error), "error");
    } finally {
      setRefreshing(false);
    }
  };

  useEffect(() => {
    void loadJobs();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (loading) return <PageSpinner label="Loading remote client jobs..." />;

  return (
    <div className="space-y-5">
      <BackButton />
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Remote Client</h1>
          <p className="mt-1 text-sm text-slate-500">
            Recent remote and part-time opportunities for technology, marketing, websites, voice AI, and social media.
          </p>
        </div>
        <Button onClick={() => void refreshJobs()} loading={refreshing}>
          <RefreshCw className="h-4 w-4" /> Refresh jobs
        </Button>
      </div>

      <Card className="p-4">
        <div className="grid gap-3 md:grid-cols-[1fr_180px_170px]">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              value={keyword}
              onChange={(event) => setKeyword(event.target.value)}
              onKeyDown={(event) => event.key === "Enter" && void loadJobs()}
              placeholder="Search tech, AI, marketing..."
              className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm"
            />
          </div>
          <select value={country} onChange={(event) => setCountry(event.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">All locations</option>
            <option value="India">India</option>
            <option value="United States">USA</option>
            <option value="United Kingdom">UK</option>
            <option value="Canada">Canada</option>
            <option value="Europe">Europe</option>
            <option value="Worldwide">Worldwide</option>
          </select>
          <select value={employmentType} onChange={(event) => setEmploymentType(event.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">All work types</option>
            <option value="part-time">Part-time</option>
            <option value="contract">Contract</option>
            <option value="full-time">Full-time</option>
            <option value="internship">Internship</option>
          </select>
        </div>
        <Button className="mt-3" size="sm" variant="outline" onClick={() => void loadJobs()}>Apply filters</Button>
      </Card>

      {jobs.length === 0 ? (
        <Card className="p-10 text-center">
          <p className="text-sm font-medium text-slate-700">No recent remote jobs found</p>
          <p className="mt-1 text-xs text-slate-500">Refresh jobs to fetch the latest listings.</p>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {jobs.map((job) => (
            <Card key={job.id} className="p-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="text-sm font-bold text-slate-900">{job.title}</h2>
                  <p className="mt-1 text-xs font-medium text-blue-700">{job.company}</p>
                </div>
                <Badge tone="success">{job.work_mode}</Badge>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                {job.category && <Badge tone="info">{job.category}</Badge>}
                <Badge>{job.employment_type}</Badge>
                {job.country && <Badge tone="neutral">{job.country}</Badge>}
              </div>
              <p className="mt-3 text-xs text-slate-600">{job.location || "Location varies"}</p>
              {job.salary_text && <p className="mt-1 text-xs font-medium text-emerald-700">{job.salary_text}</p>}
              {job.description && <p className="mt-3 line-clamp-3 text-xs text-slate-500">{job.description}</p>}
              <div className="mt-4 flex items-center justify-between">
                <span className="text-[11px] text-slate-400">Source: {job.source}</span>
                {job.source_url && (
                  <a href={job.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs font-semibold text-blue-600 hover:underline">
                    View job <ExternalLink className="h-3 w-3" />
                  </a>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
