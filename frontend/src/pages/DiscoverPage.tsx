import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Compass, Download, ExternalLink, MapPin, Play, Plus, Search, Share2, Trash2, Upload, X } from "lucide-react";
import { api, getErrorMessage } from "@/services/api";
import { useToast } from "@/hooks/useToast";
import type {
  BusinessSummary,
  DiscoverySearchResult,
  PlaceCandidate,
  PlaceLookupResult,
} from "@/types/api";
import { BackButton } from "@/components/BackButton";
import { Badge, Button, Card, ScorePill, classificationTone } from "@/components/ui";
import { COUNTRY_PHONE_OPTIONS, formatPhoneForCountry } from "@/utils/contact";

export function DiscoverPage() {
  const { notify } = useToast();

  // Discovery search state (clean blank inputs)
  const [continent, setContinent] = useState("");
  const [country, setCountry] = useState("");
  const [stateVal, setStateVal] = useState("");
  const [city, setCity] = useState("");
  const [village, setVillage] = useState("");
  const [category, setCategory] = useState("");
  const [keyword, setKeyword] = useState("");
  const [limit, setLimit] = useState(20);
  const [autoAudit, setAutoAudit] = useState(true);
  const [excludeClosed, setExcludeClosed] = useState(true);
  const [excludeSuspicious, setExcludeSuspicious] = useState(false);
  const [searching, setSearching] = useState(false);
  const [searchResult, setSearchResult] = useState<DiscoverySearchResult | null>(null);

  // CSV / Excel import state
  const [uploading, setUploading] = useState(false);
  const [importSummary, setImportSummary] = useState<string | null>(null);

  // Manual add state
  const [manualName, setManualName] = useState("");
  const [manualCategory, setManualCategory] = useState("");
  const [manualAddress, setManualAddress] = useState("");
  const [manualCity, setManualCity] = useState("");
  const [manualState, setManualState] = useState("");
  const [manualCountry, setManualCountry] = useState("");
  const [manualPhone, setManualPhone] = useState("");
  const [manualEmail, setManualEmail] = useState("");
  const [manualWebsite, setManualWebsite] = useState("");
  const [manualDescription, setManualDescription] = useState("");
  // Optional social media links
  const [manualInstagram, setManualInstagram] = useState("");
  const [manualFacebook, setManualFacebook] = useState("");
  const [manualLinkedIn, setManualLinkedIn] = useState("");
  const [manualYouTube, setManualYouTube] = useState("");
  const [manualTikTok, setManualTikTok] = useState("");
  const [manualX, setManualX] = useState("");
  const [manualPinterest, setManualPinterest] = useState("");
  const [manualOtherSocial, setManualOtherSocial] = useState("");
  const [addingManual, setAddingManual] = useState(false);
  const [auditingId, setAuditingId] = useState<string | null>(null);

  // Google Maps-style single business search & direct audit state
  const [quickQuery, setQuickQuery] = useState("");
  const [lookingUp, setLookingUp] = useState(false);
  const [lookupResult, setLookupResult] = useState<PlaceLookupResult | null>(null);
  const [selectingKey, setSelectingKey] = useState<string | null>(null);
  const [selectedBusiness, setSelectedBusiness] = useState<BusinessSummary | null>(null);
  const [selectedResultIds, setSelectedResultIds] = useState<string[]>([]);
  const [deletingResults, setDeletingResults] = useState(false);

  const clearSearchForm = async () => {
    if (searchResult) {
      const ok = window.confirm(
        "Clear all unsaved search results? Your saved leads and CRM records will remain safe and will not be deleted."
      );
      if (!ok) return;
      try {
        await api.post("/leads/clear-unsaved");
      } catch (err) {
        notify(getErrorMessage(err), "error");
        return;
      }
    }
    setContinent("");
    setCountry("");
    setStateVal("");
    setCity("");
    setVillage("");
    setCategory("");
    setKeyword("");
    setSearchResult(null);
    setSelectedResultIds([]);
  };

  const clearManualForm = () => {
    setManualName("");
    setManualCategory("");
    setManualAddress("");
    setManualCity("");
    setManualState("");
    setManualCountry("");
    setManualPhone("");
    setManualEmail("");
    setManualWebsite("");
    setManualDescription("");
    setManualInstagram("");
    setManualFacebook("");
    setManualLinkedIn("");
    setManualYouTube("");
    setManualTikTok("");
    setManualX("");
    setManualPinterest("");
    setManualOtherSocial("");
  };

  const deleteSelectedDiscoveryResults = async () => {
    if (selectedResultIds.length === 0) return;
    if (!window.confirm(`Delete ${selectedResultIds.length} selected business record(s) from database?`)) {
      return;
    }
    setDeletingResults(true);
    try {
      const res = await api.post<{ deleted_count: number }>("/businesses/bulk-delete", {
        business_ids: selectedResultIds,
      });
      notify(`Deleted ${res.data.deleted_count} business record(s)`, "success");
      setSearchResult((prev) =>
        prev
          ? {
              ...prev,
              businesses: prev.businesses.filter((b) => !selectedResultIds.includes(b.id)),
            }
          : null
      );
      setSelectedResultIds([]);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setDeletingResults(false);
    }
  };

  const runPlaceLookup = async (rawQuery: string) => {
    const q = rawQuery.trim();
    if (q.length < 2) {
      setLookupResult(null);
      return;
    }
    setLookingUp(true);
    try {
      const res = await api.get<PlaceLookupResult>("/discovery/lookup", {
        params: { q, limit: 8 },
      });
      setLookupResult(res.data);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setLookingUp(false);
    }
  };

  useEffect(() => {
    const q = quickQuery.trim();
    if (q.length < 3) {
      if (q.length === 0) setLookupResult(null);
      return;
    }
    const timer = window.setTimeout(() => {
      void runPlaceLookup(q);
    }, 550);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [quickQuery]);

  const handleQuickLookupSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (quickQuery.trim().length < 2) {
      notify("Enter at least 2 characters to search a business.", "error");
      return;
    }
    await runPlaceLookup(quickQuery);
  };

  const handleSelectCandidate = async (candidate: PlaceCandidate, runAuditNow: boolean) => {
    setSelectingKey(candidate.candidate_id);
    try {
      const res = await api.post<BusinessSummary>("/discovery/select", {
        business_id: candidate.business_id || undefined,
        name: candidate.name,
        category: candidate.category || "General Business",
        description: candidate.description || undefined,
        address: candidate.address || undefined,
        city: candidate.city || undefined,
        state: candidate.state || undefined,
        country: candidate.country || undefined,
        primary_phone: candidate.primary_phone || undefined,
        website_url: candidate.website_url || undefined,
        business_status: candidate.business_status || "OPERATIONAL",
        google_rating: candidate.google_rating ?? undefined,
        google_review_count: candidate.google_review_count ?? undefined,
        source_name: candidate.source_name || "Google Places API",
        source_record_url: candidate.source_record_url || undefined,
        external_id: candidate.external_id || undefined,
        run_audit: runAuditNow,
      });
      setSelectedBusiness(res.data);
      setLookupResult(null);
      notify(
        runAuditNow
          ? `Selected & audited "${res.data.name}"`
          : `Selected "${res.data.name}"`,
        "success"
      );
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSelectingKey(null);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    setSearching(true);
    try {
      const res = await api.post<DiscoverySearchResult>("/discovery/search", {
        continent: continent || undefined,
        country: country || undefined,
        state: stateVal || undefined,
        city: city || undefined,
        village: village || undefined,
        category,
        keyword: keyword || undefined,
        limit,
        auto_audit: autoAudit,
        exclude_closed: excludeClosed,
        exclude_suspicious: excludeSuspicious,
      });
      setSearchResult(res.data);
      if (res.data.warning) {
        notify(res.data.warning, "info");
      } else {
        notify(`Discovered ${res.data.discovered_count} businesses (${res.data.created_count} new)`, "success");
      }
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSearching(false);
    }
  };

  const handleTemplateDownload = async () => {
    try {
      const res = await api.get("/discovery/template", { responseType: "blob" });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const a = document.createElement("a");
      a.href = url;
      a.download = "bizscope_import_template.csv";
      a.click();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    const formData = new FormData();
    formData.append("file", file);
    try {
      const res = await api.post<{
        filename: string;
        total_rows: number;
        created_count: number;
        duplicate_merged_count: number;
      }>("/discovery/import", formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      const msg = `Imported ${res.data.total_rows} rows from ${res.data.filename}: ${res.data.created_count} created, ${res.data.duplicate_merged_count} merged as duplicates.`;
      setImportSummary(msg);
      notify(msg, "success");
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  };

  const handleManualAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanName = manualName.trim();
    const cleanCategory = manualCategory.trim() || "General Business";
    if (cleanName.length < 2) {
      notify("Please enter a business name (at least 2 characters).", "error");
      return;
    }

    const socialPayload: Record<string, string> = {};
    const socialEntries: [string, string][] = [
      ["instagram", manualInstagram],
      ["facebook", manualFacebook],
      ["linkedin", manualLinkedIn],
      ["youtube", manualYouTube],
      ["tiktok", manualTikTok],
      ["x", manualX],
      ["pinterest", manualPinterest],
      ["other", manualOtherSocial],
    ];
    for (const [key, val] of socialEntries) {
      if (val.trim()) {
        socialPayload[key] = val.trim();
      }
    }

    setAddingManual(true);
    try {
      const res = await api.post<BusinessSummary>("/businesses", {
        name: cleanName,
        category: cleanCategory,
        description: manualDescription.trim() || undefined,
        address: manualAddress.trim() || undefined,
        city: manualCity.trim() || undefined,
        state: manualState.trim() || undefined,
        country: manualCountry.trim() || undefined,
        primary_phone: formatPhoneForCountry(manualPhone.trim(), manualCountry) || undefined,
        primary_email: manualEmail.trim() || undefined,
        website_url: manualWebsite.trim() || undefined,
        social_links: Object.keys(socialPayload).length > 0 ? socialPayload : undefined,
      });
      notify(`Added "${res.data.name}"`, "success");
      setManualName("");
      setManualCategory("");
      setManualAddress("");
      setManualCity("");
      setManualState("");
      setManualCountry("");
      setManualPhone("");
      setManualEmail("");
      setManualWebsite("");
      setManualDescription("");
      setManualInstagram("");
      setManualFacebook("");
      setManualLinkedIn("");
      setManualYouTube("");
      setManualTikTok("");
      setManualX("");
      setManualPinterest("");
      setManualOtherSocial("");
      setSearchResult((prev) =>
        prev
          ? { ...prev, businesses: [res.data, ...prev.businesses] }
          : {
              query: {},
              source: "Manual Entry",
              attribution: "User-entered record",
              discovered_count: 1,
              created_count: 1,
              duplicate_merged_count: 0,
              businesses: [res.data],
            }
      );
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setAddingManual(false);
    }
  };

  const runQuickAudit = async (businessId: string) => {
    setAuditingId(businessId);
    try {
      await api.post(`/audits/${businessId}/run`);
      notify("Website audit completed", "success");
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setAuditingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-start gap-3">
        <BackButton fallbackPath="/dashboard" className="mt-1" />
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Discover Businesses</h1>
          <p className="text-sm text-slate-500">
            Search any business by name like Google Maps to audit it immediately, run regional portal discovery, or import/add records.
          </p>
        </div>
      </div>

      {/* Google Maps-style Business Search & Direct Audit */}
      <Card className="p-5 border-blue-200 bg-gradient-to-br from-white to-blue-50/30">
        <div className="flex items-center gap-2 mb-2">
          <MapPin className="h-5 w-5 text-blue-600" />
          <h2 className="text-base font-semibold text-slate-900">
            Quick Business Search &amp; Audit (Google Maps Style)
          </h2>
        </div>
        <p className="text-xs text-slate-500 mb-3">
          Type any business name and city to find it on Google Places or your workspace, then select the exact business to run its audit.
        </p>
        <form onSubmit={handleQuickLookupSubmit} className="flex flex-col sm:flex-row gap-2">
          <div className="relative flex-1">
            <Search className="h-4 w-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              name="google_maps_business_lookup"
              autoComplete="off"
              value={quickQuery}
              onChange={(e) => setQuickQuery(e.target.value)}
              placeholder="Search business name & location (e.g. Apex Waterproofing Pune, Prop Hunger...)"
              className="w-full rounded-lg border border-slate-300 bg-white pl-10 pr-9 py-2.5 text-sm focus:border-blue-500 focus:outline-none"
            />
            {quickQuery && (
              <button
                type="button"
                onClick={() => {
                  setQuickQuery("");
                  setLookupResult(null);
                }}
                aria-label="Clear search"
                className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
          <Button type="submit" loading={lookingUp} className="px-5 shrink-0">
            <Search className="h-4 w-4" /> Find Business
          </Button>
        </form>

        {lookupResult && (
          <div className="mt-3 rounded-lg border border-slate-200 bg-white overflow-hidden">
            {lookupResult.warning && (
              <div className="bg-amber-50 border-b border-amber-200 px-4 py-2 text-xs text-amber-800">
                {lookupResult.warning}
              </div>
            )}
            {lookupResult.items.length === 0 ? (
              <div className="p-4 text-xs text-slate-500">
                No businesses found matching &ldquo;{lookupResult.query}&rdquo;. Try adding the city name or add it manually below.
              </div>
            ) : (
              <div className="divide-y divide-slate-100 max-h-96 overflow-y-auto">
                {lookupResult.items.map((item) => (
                  <div
                    key={item.candidate_id}
                    className="p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-slate-50 transition-colors"
                  >
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-sm text-slate-900">{item.name}</span>
                        <Badge tone="neutral">{item.category}</Badge>
                        <Badge tone={item.already_saved ? "info" : "success"}>
                          {item.already_saved ? "In Workspace" : "Google Maps"}
                        </Badge>
                        {item.google_rating !== null && item.google_rating !== undefined && (
                          <span className="text-xs font-medium text-amber-700">
                            ★ {item.google_rating} ({item.google_review_count ?? 0})
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-slate-500 truncate">
                        {[item.address, item.city, item.country].filter(Boolean).join(", ") || "Address not listed"}
                      </p>
                      <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600">
                        {item.primary_phone && (
                          <span>Tel: {formatPhoneForCountry(item.primary_phone, item.country)}</span>
                        )}
                        <span>
                          Website:{" "}
                          {item.website_url ? (
                            <a
                              href={item.website_url}
                              target="_blank"
                              rel="noreferrer"
                              className="text-blue-600 hover:underline"
                            >
                              {item.website_url}
                            </a>
                          ) : (
                            <span className="text-slate-400">None</span>
                          )}
                        </span>
                        {item.source_record_url && (
                          <a
                            href={item.source_record_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-blue-600 hover:underline"
                          >
                            Maps <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <Button
                        size="sm"
                        variant="outline"
                        loading={selectingKey === item.candidate_id}
                        onClick={() => handleSelectCandidate(item, false)}
                      >
                        Select
                      </Button>
                      <Button
                        size="sm"
                        loading={selectingKey === item.candidate_id}
                        onClick={() => handleSelectCandidate(item, true)}
                      >
                        <Play className="h-3.5 w-3.5" /> Select &amp; Audit
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {selectedBusiness && (
          <div className="mt-4 rounded-lg border border-emerald-200 bg-white p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wide text-emerald-700">
                    Selected Business
                  </span>
                  <Badge tone={classificationTone(selectedBusiness.website_classification)}>
                    {selectedBusiness.website_classification}
                  </Badge>
                  <Badge
                    tone={selectedBusiness.ssl_certified.startsWith("Yes") ? "success" : "warning"}
                  >
                    SSL: {selectedBusiness.ssl_certified}
                  </Badge>
                </div>
                <h3 className="text-lg font-bold text-slate-900 mt-1">{selectedBusiness.name}</h3>
                <p className="text-xs text-slate-500">
                  {selectedBusiness.category}
                  {selectedBusiness.address ? ` • ${selectedBusiness.address}` : ""}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <ScorePill score={selectedBusiness.technical_health_score} label="Tech Health" />
                <ScorePill score={selectedBusiness.opportunity_score} label="Opportunity" />
              </div>
            </div>

            <div className="mt-3 grid sm:grid-cols-2 gap-2 text-xs text-slate-600 bg-slate-50 rounded-lg p-3">
              <div>
                <strong>Website Activity:</strong> {selectedBusiness.website_activity}
              </div>
              <div>
                <strong>Website:</strong> {selectedBusiness.website_url || "No website recorded"}
              </div>
              <div className="sm:col-span-2">
                <strong>Audit Notes &amp; Changes Needed:</strong> {selectedBusiness.changes_needed}
              </div>
            </div>

            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                variant="outline"
                loading={auditingId === selectedBusiness.id}
                onClick={async () => {
                  setAuditingId(selectedBusiness.id);
                  try {
                    await api.post(`/audits/${selectedBusiness.id}/run`);
                    const refreshed = await api.post<BusinessSummary>("/discovery/select", {
                      business_id: selectedBusiness.id,
                      name: selectedBusiness.name,
                      run_audit: false,
                    });
                    setSelectedBusiness(refreshed.data);
                    notify("Audit refreshed", "success");
                  } catch (err) {
                    notify(getErrorMessage(err), "error");
                  } finally {
                    setAuditingId(null);
                  }
                }}
              >
                <Play className="h-3.5 w-3.5" /> Re-run Audit
              </Button>
              <Link
                to={`/businesses/${selectedBusiness.id}`}
                className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700"
              >
                Open Full Audit Profile →
              </Link>
              <Link
                to={`/social/${selectedBusiness.id}`}
                className="inline-flex items-center gap-1 rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-medium text-blue-700 hover:bg-blue-100"
              >
                <Share2 className="h-3.5 w-3.5" /> Social &amp; Ads Audit
              </Link>
              <Button
                size="sm"
                variant="outline"
                onClick={() => setSelectedBusiness(null)}
              >
                <X className="h-3.5 w-3.5" /> Clear Selected
              </Button>
              <Button
                size="sm"
                variant="danger"
                onClick={async () => {
                  if (!window.confirm(`Delete "${selectedBusiness.name}" permanently?`)) return;
                  try {
                    await api.delete(`/businesses/${selectedBusiness.id}`);
                    notify(`Deleted "${selectedBusiness.name}"`, "success");
                    setSelectedBusiness(null);
                  } catch (err) {
                    notify(getErrorMessage(err), "error");
                  }
                }}
              >
                <Trash2 className="h-3.5 w-3.5" /> Delete
              </Button>
            </div>
          </div>
        )}
      </Card>

      <div className="grid lg:grid-cols-3 gap-6">
        {/* Search Form */}
        <Card className="p-6 lg:col-span-2">
          <div className="flex items-center gap-2 mb-4">
            <Compass className="h-5 w-5 text-blue-600" />
            <h2 className="text-base font-semibold text-slate-900">
              Business Discovery Search
            </h2>
          </div>
          <form onSubmit={handleSearch} className="grid sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Continent</label>
              <input
                value={continent}
                onChange={(e) => setContinent(e.target.value)}
                placeholder="e.g. Asia"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Country</label>
              <input
                value={country}
                onChange={(e) => setCountry(e.target.value)}
                placeholder="e.g. India"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">State / Region</label>
              <input
                value={stateVal}
                onChange={(e) => setStateVal(e.target.value)}
                placeholder="e.g. Maharashtra"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">City / District</label>
              <input
                value={city}
                onChange={(e) => setCity(e.target.value)}
                placeholder="e.g. Pune"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Village / Area / Locality</label>
              <input
                value={village}
                onChange={(e) => setVillage(e.target.value)}
                placeholder="e.g. Baner, Hinjewadi, Mulshi"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Business Category *</label>
              <input
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                required
                placeholder="e.g. Waterproofing Services"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Optional Keyword</label>
              <input
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                placeholder="Optional name filter"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Max Results</label>
              <input
                type="number"
                min={1}
                max={100}
                value={limit}
                onChange={(e) => setLimit(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="sm:col-span-2 flex flex-col justify-end gap-2">
              <div className="flex flex-wrap gap-4">
                <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={excludeClosed}
                    onChange={(e) => setExcludeClosed(e.target.checked)}
                  />
                  Exclude Temporarily & Permanently Closed GBP
                </label>
                <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={excludeSuspicious}
                    onChange={(e) => setExcludeSuspicious(e.target.checked)}
                  />
                  Filter out suspicious / fake-risk map pins
                </label>
                <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={autoAudit}
                    onChange={(e) => setAutoAudit(e.target.checked)}
                  />
                  Auto-audit websites, SSL, bio & tips (top 8)
                </label>
              </div>
              <div className="flex flex-wrap items-center gap-2 mt-1">
                <Button type="submit" loading={searching} className="px-6">
                  Search Business Portals
                </Button>
                <Button type="button" variant="outline" onClick={clearSearchForm}>
                  <X className="h-3.5 w-3.5" /> Clear Form / Results
                </Button>
              </div>
            </div>
          </form>
          <p className="mt-3 text-xs text-slate-400">
            Data attribution: Google Places API & © OpenStreetMap contributors (ODbL). Duplicate businesses are merged automatically.
          </p>
        </Card>

        {/* CSV / Excel Import */}
        <Card className="p-6 flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-2 mb-3">
              <Upload className="h-5 w-5 text-blue-600" />
              <h2 className="text-base font-semibold text-slate-900">CSV / Excel Import</h2>
            </div>
            <p className="text-xs text-slate-600 mb-4">
              Upload `.csv` or `.xlsx` business directories. Columns like name, category, city, phone, email, and website are mapped automatically.
            </p>
            <Button variant="outline" size="sm" onClick={handleTemplateDownload} className="mb-4">
              <Download className="h-3.5 w-3.5" /> Download CSV Template
            </Button>
            <label className="block cursor-pointer rounded-xl border-2 border-dashed border-slate-300 p-5 text-center hover:border-blue-500 transition-colors">
              <input
                type="file"
                accept=".csv,.xlsx,.xls"
                onChange={handleFileUpload}
                disabled={uploading}
                className="hidden"
              />
              <span className="text-sm font-medium text-blue-600">
                {uploading ? "Uploading & deduplicating..." : "Click to upload CSV or Excel"}
              </span>
              <span className="block text-xs text-slate-400 mt-1">Max 5 MB</span>
            </label>
          </div>
          {importSummary && (
            <div className="mt-4 rounded-lg bg-emerald-50 border border-emerald-200 p-3 text-xs text-emerald-800">
              {importSummary}
            </div>
          )}
        </Card>
      </div>

      {/* Manual Business Entry */}
      <Card className="p-6">
        <div className="flex items-center gap-2 mb-1">
          <Plus className="h-5 w-5 text-blue-600" />
          <h2 className="text-base font-semibold text-slate-900">Add Single Business Manually</h2>
        </div>
        <p className="text-xs text-slate-500 mb-4">
          Enter verified business details. Website, contact, and social media links are all optional.
        </p>
        <form onSubmit={handleManualAdd} autoComplete="off" className="space-y-4">
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Business Name *</label>
              <input
                name="manual_business_name"
                autoComplete="off"
                required
                placeholder="e.g. Apex Digital Studio"
                value={manualName}
                onChange={(e) => setManualName(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Category *</label>
              <input
                name="manual_business_category"
                autoComplete="off"
                required
                placeholder="e.g. Waterproofing Services"
                value={manualCategory}
                onChange={(e) => setManualCategory(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Phone</label>
              <input
                name="manual_business_phone"
                autoComplete="off"
                placeholder="+91 98..."
                value={manualPhone}
                onChange={(e) => setManualPhone(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Email</label>
              <input
                name="manual_business_email"
                type="email"
                autoComplete="off"
                placeholder="contact@business.com"
                value={manualEmail}
                onChange={(e) => setManualEmail(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Website (Optional)</label>
              <input
                name="manual_business_website"
                autoComplete="off"
                placeholder="https://example.com"
                value={manualWebsite}
                onChange={(e) => setManualWebsite(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">City</label>
              <input
                name="manual_business_city"
                autoComplete="off"
                placeholder="City"
                value={manualCity}
                onChange={(e) => setManualCity(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">State</label>
              <input
                name="manual_business_state"
                autoComplete="off"
                placeholder="State / Region"
                value={manualState}
                onChange={(e) => setManualState(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Country</label>
              <select
                name="manual_business_country"
                value={manualCountry}
                onChange={(e) => setManualCountry(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="">Select country</option>
                {COUNTRY_PHONE_OPTIONS.map((option) => (
                  <option key={option.name} value={option.name}>
                    {option.flag} {option.name} ({option.dialCode})
                  </option>
                ))}
              </select>
            </div>
            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-slate-600 mb-1">Address</label>
              <input
                name="manual_business_address"
                autoComplete="off"
                placeholder="Street, area, or landmark"
                value={manualAddress}
                onChange={(e) => setManualAddress(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-slate-600 mb-1">Business Description / Notes</label>
              <input
                name="manual_business_description"
                autoComplete="off"
                placeholder="Short company bio or service notes"
                value={manualDescription}
                onChange={(e) => setManualDescription(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
            <p className="text-xs font-semibold text-slate-700 mb-2">
              Social Media Links <span className="font-normal text-slate-500">(Optional — leave blank if not available)</span>
            </p>
            <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
              <input
                name="manual_social_instagram"
                autoComplete="off"
                placeholder="Instagram URL (optional)"
                value={manualInstagram}
                onChange={(e) => setManualInstagram(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
              <input
                name="manual_social_facebook"
                autoComplete="off"
                placeholder="Facebook URL (optional)"
                value={manualFacebook}
                onChange={(e) => setManualFacebook(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
              <input
                name="manual_social_linkedin"
                autoComplete="off"
                placeholder="LinkedIn URL (optional)"
                value={manualLinkedIn}
                onChange={(e) => setManualLinkedIn(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
              <input
                name="manual_social_youtube"
                autoComplete="off"
                placeholder="YouTube URL (optional)"
                value={manualYouTube}
                onChange={(e) => setManualYouTube(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
              <input
                name="manual_social_tiktok"
                autoComplete="off"
                placeholder="TikTok URL (optional)"
                value={manualTikTok}
                onChange={(e) => setManualTikTok(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
              <input
                name="manual_social_x"
                autoComplete="off"
                placeholder="X / Twitter URL (optional)"
                value={manualX}
                onChange={(e) => setManualX(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
              <input
                name="manual_social_pinterest"
                autoComplete="off"
                placeholder="Pinterest URL (optional)"
                value={manualPinterest}
                onChange={(e) => setManualPinterest(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
              <input
                name="manual_social_other"
                autoComplete="off"
                placeholder="Other Social URL (optional)"
                value={manualOtherSocial}
                onChange={(e) => setManualOtherSocial(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button type="submit" loading={addingManual}>
              Save Business
            </Button>
            <Button type="button" variant="outline" onClick={clearManualForm}>
              <X className="h-3.5 w-3.5" /> Clear Fields
            </Button>
          </div>
        </form>
      </Card>

      {/* Search Results */}
      {searchResult && (
        <Card className="p-6">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Discovery Results ({searchResult.businesses.length})
              </h2>
              <p className="text-xs text-slate-500">
                Source: {searchResult.source} • {searchResult.attribution}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {selectedResultIds.length > 0 && (
                <Button
                  size="sm"
                  variant="danger"
                  loading={deletingResults}
                  onClick={deleteSelectedDiscoveryResults}
                >
                  <Trash2 className="h-3.5 w-3.5" /> Delete Selected ({selectedResultIds.length})
                </Button>
              )}
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  setSearchResult(null);
                  setSelectedResultIds([]);
                }}
              >
                <X className="h-3.5 w-3.5" /> Clear Results
              </Button>
              <Link to="/businesses" className="text-xs font-medium text-blue-600 hover:underline">
                Open All Businesses →
              </Link>
            </div>
          </div>
          {searchResult.warning && (
            <div className="mb-4 rounded-lg bg-amber-50 border border-amber-200 p-3 text-xs text-amber-800">
              {searchResult.warning}
            </div>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs text-slate-500">
                <tr>
                  <th className="py-2 pr-3">
                    <input
                      type="checkbox"
                      aria-label="Select all discovery results"
                      checked={
                        searchResult.businesses.length > 0 &&
                        selectedResultIds.length === searchResult.businesses.length
                      }
                      onChange={(e) =>
                        setSelectedResultIds(
                          e.target.checked ? searchResult.businesses.map((x) => x.id) : []
                        )
                      }
                    />
                  </th>
                  <th className="py-2 pr-4">Business</th>
                  <th className="py-2 pr-4">Location</th>
                  <th className="py-2 pr-4">Website</th>
                  <th className="py-2 pr-4">Social Search</th>
                  <th className="py-2 pr-4">Status</th>
                  <th className="py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {searchResult.businesses.map((b) => (
                  <tr key={b.id}>
                    <td className="py-3 pr-3">
                      <input
                        type="checkbox"
                        aria-label={`Select ${b.name}`}
                        checked={selectedResultIds.includes(b.id)}
                        onChange={() =>
                          setSelectedResultIds((prev) =>
                            prev.includes(b.id)
                              ? prev.filter((id) => id !== b.id)
                              : [...prev, b.id]
                          )
                        }
                      />
                    </td>
                    <td className="py-3 pr-4 font-medium">
                      <Link to={`/businesses/${b.id}`} className="text-slate-900 hover:text-blue-600">
                        {b.name}
                      </Link>
                      <div className="text-xs text-slate-400">{b.category}</div>
                    </td>
                    <td className="py-3 pr-4 text-xs text-slate-600">
                      {[b.city, b.country].filter(Boolean).join(", ") || "—"}
                    </td>
                    <td className="py-3 pr-4 text-xs text-slate-600 truncate max-w-[200px]">
                      {b.website_url || "None"}
                    </td>
                    <td className="py-3 pr-4">
                      <div className="flex max-w-[220px] flex-wrap gap-1">
                        {(b.social_search_links || []).map((link) => (
                          <a
                            key={link.platform}
                            href={link.web_search_url}
                            target="_blank"
                            rel="noreferrer"
                            className="rounded border border-slate-200 px-1.5 py-0.5 text-[10px] font-medium text-blue-600 hover:bg-blue-50"
                          >
                            {link.label}
                          </a>
                        ))}
                      </div>
                    </td>
                    <td className="py-3 pr-4">
                      <Badge tone={classificationTone(b.website_classification)}>
                        {b.website_classification}
                      </Badge>
                    </td>
                    <td className="py-3 text-right">
                      <Button
                        size="sm"
                        variant="outline"
                        loading={auditingId === b.id}
                        onClick={() => runQuickAudit(b.id)}
                      >
                        <Play className="h-3 w-3" /> Audit
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
