import { useEffect, useState } from "react";
import {
  Briefcase,
  Download,
  Edit3,
  Eye,
  FileText,
  GraduationCap,
  Power,
  Search,
  Trash2,
  Upload,
  UserPlus,
  X,
} from "lucide-react";
import { api, getErrorMessage } from "@/services/api";
import { useToast } from "@/hooks/useToast";
import { UserAvatar } from "@/components/UserAvatar";
import { Badge, Button, Card } from "@/components/ui";

export interface StaffDocumentRow {
  id: string;
  original_filename: string;
  content_type?: string | null;
  file_size_bytes: number;
  download_url: string;
  created_at: string;
}

export interface StaffProfileRow {
  id: string;
  organization_id: string;
  profile_category: "employee" | "intern";
  record_code: string;
  full_name: string;
  photo_url?: string | null;
  mobile_number: string;
  email: string;
  address: string;
  college_university: string;
  department: string;
  designation: string;
  date_of_joining: string;
  monthly_salary: string;
  salary_stipend: string;
  internship_start_date: string;
  internship_end_date: string;
  status: "ACTIVE" | "DEACTIVATED" | string;
  documents: StaffDocumentRow[];
  created_at: string;
  updated_at: string;
}

interface StaffListResponse {
  items: StaffProfileRow[];
  counts: {
    employee: number;
    intern: number;
    total: number;
  };
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function EmployeeManagementSection() {
  const { notify } = useToast();

  const [activeCategory, setActiveCategory] = useState<"employee" | "intern">("employee");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"" | "ACTIVE" | "DEACTIVATED">("");
  const [items, setItems] = useState<StaffProfileRow[]>([]);
  const [counts, setCounts] = useState({ employee: 0, intern: 0, total: 0 });
  const [loading, setLoading] = useState(true);

  // Add / Edit form state (strictly two modes: employee | intern)
  const [formOpen, setFormOpen] = useState(false);
  const [formCategory, setFormCategory] = useState<"employee" | "intern">("employee");
  const [editingRow, setEditingRow] = useState<StaffProfileRow | null>(null);
  const [saving, setSaving] = useState(false);

  const [fullName, setFullName] = useState("");
  const [mobileNumber, setMobileNumber] = useState("");
  const [email, setEmail] = useState("");
  const [address, setAddress] = useState("");
  const [collegeUniversity, setCollegeUniversity] = useState("");
  const [department, setDepartment] = useState("");
  const [designation, setDesignation] = useState("");
  const [dateOfJoining, setDateOfJoining] = useState("");
  const [monthlySalary, setMonthlySalary] = useState("");
  const [salaryStipend, setSalaryStipend] = useState("");
  const [internshipStartDate, setInternshipStartDate] = useState("");
  const [internshipEndDate, setInternshipEndDate] = useState("");
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [photoPreviewUrl, setPhotoPreviewUrl] = useState<string | null>(null);
  const [documentFiles, setDocumentFiles] = useState<File[]>([]);

  // View details modal/drawer state
  const [viewingRow, setViewingRow] = useState<StaffProfileRow | null>(null);

  const loadStaff = async (
    category = activeCategory,
    search = searchQuery,
    statusVal = statusFilter
  ) => {
    setLoading(true);
    try {
      const res = await api.get<StaffListResponse>("/admin/staff", {
        params: {
          category,
          ...(search.trim() ? { search: search.trim() } : {}),
          ...(statusVal ? { status_filter: statusVal } : {}),
        },
      });
      setItems(res.data.items || []);
      setCounts(res.data.counts || { employee: 0, intern: 0, total: 0 });
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadStaff(activeCategory, searchQuery, statusFilter);
  }, [activeCategory, statusFilter]);

  useEffect(() => {
    const timer = setTimeout(() => {
      void loadStaff(activeCategory, searchQuery, statusFilter);
    }, 220);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  const resetForm = () => {
    setEditingRow(null);
    setFullName("");
    setMobileNumber("");
    setEmail("");
    setAddress("");
    setCollegeUniversity("");
    setDepartment("");
    setDesignation("");
    setDateOfJoining("");
    setMonthlySalary("");
    setSalaryStipend("");
    setInternshipStartDate("");
    setInternshipEndDate("");
    setPhotoFile(null);
    if (photoPreviewUrl && photoPreviewUrl.startsWith("blob:")) {
      URL.revokeObjectURL(photoPreviewUrl);
    }
    setPhotoPreviewUrl(null);
    setDocumentFiles([]);
  };

  const openAddForm = (category: "employee" | "intern") => {
    resetForm();
    setFormCategory(category);
    setActiveCategory(category);
    setFormOpen(true);
  };

  const openEditForm = (row: StaffProfileRow) => {
    resetForm();
    setEditingRow(row);
    setFormCategory(row.profile_category);
    setFullName(row.full_name);
    setMobileNumber(row.mobile_number);
    setEmail(row.email);
    setAddress(row.address || "");
    setCollegeUniversity(row.college_university || "");
    setDepartment(row.department);
    setDesignation(row.designation);
    setDateOfJoining(row.date_of_joining || "");
    setMonthlySalary(row.monthly_salary || "");
    setSalaryStipend(row.salary_stipend || "");
    setInternshipStartDate(row.internship_start_date || "");
    setInternshipEndDate(row.internship_end_date || "");
    setPhotoPreviewUrl(row.photo_url || null);
    setFormOpen(true);
  };

  const handlePhotoSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] || null;
    e.target.value = "";
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) {
      notify("Profile photograph must be 2 MB or smaller.", "error");
      return;
    }
    if (photoPreviewUrl && photoPreviewUrl.startsWith("blob:")) {
      URL.revokeObjectURL(photoPreviewUrl);
    }
    setPhotoFile(file);
    setPhotoPreviewUrl(URL.createObjectURL(file));
  };

  const handleDocumentsSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []);
    e.target.value = "";
    if (files.length === 0) return;
    setDocumentFiles((prev) => [...prev, ...files]);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload =
        formCategory === "employee"
          ? {
              profile_category: "employee",
              full_name: fullName,
              mobile_number: mobileNumber,
              email,
              address,
              department,
              designation,
              date_of_joining: dateOfJoining,
              monthly_salary: monthlySalary,
            }
          : {
              profile_category: "intern",
              full_name: fullName,
              mobile_number: mobileNumber,
              email,
              college_university: collegeUniversity,
              department,
              designation,
              internship_start_date: internshipStartDate,
              internship_end_date: internshipEndDate,
              salary_stipend: salaryStipend,
            };

      let savedProfile: StaffProfileRow;
      if (editingRow) {
        const res = await api.patch<StaffProfileRow>(`/admin/staff/${editingRow.id}`, payload);
        savedProfile = res.data;
      } else {
        const res = await api.post<StaffProfileRow>("/admin/staff", payload);
        savedProfile = res.data;
      }

      if (photoFile) {
        const photoFd = new FormData();
        photoFd.append("file", photoFile);
        const photoRes = await api.post<StaffProfileRow>(
          `/admin/staff/${savedProfile.id}/photo`,
          photoFd
        );
        savedProfile = photoRes.data;
      }

      if (documentFiles.length > 0) {
        const docFd = new FormData();
        documentFiles.forEach((f) => docFd.append("files", f));
        const docRes = await api.post<StaffProfileRow>(
          `/admin/staff/${savedProfile.id}/documents`,
          docFd
        );
        savedProfile = docRes.data;
      }

      notify(
        editingRow
          ? `Updated ${savedProfile.record_code} (${savedProfile.full_name})`
          : `Created ${savedProfile.record_code} (${savedProfile.full_name})`,
        "success"
      );
      setFormOpen(false);
      resetForm();
      setActiveCategory(savedProfile.profile_category);
      await loadStaff(savedProfile.profile_category, searchQuery, statusFilter);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    } finally {
      setSaving(false);
    }
  };

  const handleToggleStatus = async (row: StaffProfileRow) => {
    const isDeactivated = row.status === "DEACTIVATED";
    const endpoint = isDeactivated
      ? `/admin/staff/${row.id}/activate`
      : `/admin/staff/${row.id}/deactivate`;
    try {
      const res = await api.post<StaffProfileRow>(endpoint);
      notify(
        `${row.record_code} (${row.full_name}) ${isDeactivated ? "activated" : "deactivated"}`,
        "success"
      );
      if (viewingRow?.id === row.id) setViewingRow(res.data);
      await loadStaff();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const handleRemoveProfile = async (row: StaffProfileRow) => {
    if (
      !window.confirm(
        `Permanently remove ${row.profile_category === "employee" ? "Employee" : "Intern"} ${row.record_code} (${row.full_name}) and all uploaded documents?`
      )
    ) {
      return;
    }
    try {
      await api.delete(`/admin/staff/${row.id}`);
      notify(`Removed ${row.record_code} (${row.full_name})`, "info");
      if (viewingRow?.id === row.id) setViewingRow(null);
      if (editingRow?.id === row.id) {
        setFormOpen(false);
        resetForm();
      }
      await loadStaff();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const handleRemovePhoto = async (row: StaffProfileRow) => {
    try {
      const res = await api.delete<StaffProfileRow>(`/admin/staff/${row.id}/photo`);
      setPhotoPreviewUrl(null);
      setPhotoFile(null);
      if (editingRow?.id === row.id) setEditingRow(res.data);
      if (viewingRow?.id === row.id) setViewingRow(res.data);
      notify(`Photograph removed for ${row.record_code}`, "info");
      await loadStaff();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const handleDownloadDocument = async (row: StaffProfileRow, doc: StaffDocumentRow) => {
    try {
      const res = await api.get(doc.download_url, { responseType: "blob" });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = doc.original_filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  const handleDeleteDocument = async (row: StaffProfileRow, doc: StaffDocumentRow) => {
    try {
      const res = await api.delete<StaffProfileRow>(
        `/admin/staff/${row.id}/documents/${doc.id}`
      );
      if (editingRow?.id === row.id) setEditingRow(res.data);
      if (viewingRow?.id === row.id) setViewingRow(res.data);
      notify(`Deleted document "${doc.original_filename}"`, "info");
      await loadStaff();
    } catch (err) {
      notify(getErrorMessage(err), "error");
    }
  };

  return (
    <Card className="p-5 space-y-5 border-slate-200">
      {/* Header with ONLY two Add options: Add Employee & Add Intern */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-slate-900">Employee Management</h2>
          <p className="text-xs text-slate-500">
            Admin-only HR directory with separate Employee &amp; Intern categories, auto-generated IDs, photographs, and documents.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={() => openAddForm("employee")}>
            <UserPlus className="h-4 w-4" />
            Add Employee
          </Button>
          <Button size="sm" variant="secondary" onClick={() => openAddForm("intern")}>
            <GraduationCap className="h-4 w-4" />
            Add Intern
          </Button>
        </div>
      </div>

      {/* Add / Edit Form */}
      {formOpen && (
        <div className="rounded-xl border border-blue-200 bg-slate-50/90 p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              {formCategory === "employee" ? (
                <Briefcase className="h-4 w-4 text-blue-600" />
              ) : (
                <GraduationCap className="h-4 w-4 text-emerald-600" />
              )}
              <h3 className="text-sm font-semibold text-slate-900">
                {editingRow
                  ? `Edit ${formCategory === "employee" ? "Employee" : "Intern"} (${editingRow.record_code})`
                  : formCategory === "employee"
                    ? "Add Employee"
                    : "Add Intern"}
              </h3>
            </div>
            <button
              type="button"
              onClick={() => {
                setFormOpen(false);
                resetForm();
              }}
              className="rounded-lg p-1 text-slate-400 hover:bg-slate-200 hover:text-slate-700"
              aria-label="Close form"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <form onSubmit={handleSubmit} className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {/* Auto-generated ID */}
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">
                {formCategory === "employee" ? "Employee ID" : "Intern ID"} (Auto-generated)
              </label>
              <input
                readOnly
                disabled
                value={
                  editingRow
                    ? editingRow.record_code
                    : formCategory === "employee"
                      ? "Auto-generated (EMP-XXXX)"
                      : "Auto-generated (INT-XXXX)"
                }
                className="w-full rounded-lg border border-slate-300 bg-slate-100 px-3 py-2 text-sm font-mono text-slate-600"
              />
            </div>

            {/* Full Name */}
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Full Name *</label>
              <input
                required
                minLength={2}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Enter full name"
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
            </div>

            {/* Mobile Number */}
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Mobile Number *</label>
              <input
                required
                minLength={6}
                value={mobileNumber}
                onChange={(e) => setMobileNumber(e.target.value)}
                placeholder="+91 98XXXXXXXX"
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
            </div>

            {/* Email Address */}
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Email Address *</label>
              <input
                required
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@company.com"
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
            </div>

            {/* Department */}
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Department *</label>
              <input
                required
                value={department}
                onChange={(e) => setDepartment(e.target.value)}
                placeholder="e.g. Engineering, Marketing, Sales"
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
            </div>

            {/* Designation */}
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Designation *</label>
              <input
                required
                value={designation}
                onChange={(e) => setDesignation(e.target.value)}
                placeholder={
                  formCategory === "employee"
                    ? "e.g. Full-Stack Developer"
                    : "e.g. Software Engineering Intern"
                }
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
            </div>

            {formCategory === "employee" ? (
              <>
                <div className="sm:col-span-2 lg:col-span-1">
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Date of Joining
                  </label>
                  <input
                    type="date"
                    value={dateOfJoining}
                    onChange={(e) => setDateOfJoining(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Monthly Salary
                  </label>
                  <input
                    type="text"
                    value={monthlySalary}
                    onChange={(e) => setMonthlySalary(e.target.value)}
                    placeholder="e.g. ₹45,000"
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
                <div className="sm:col-span-2 lg:col-span-1">
                  <label className="block text-xs font-medium text-slate-600 mb-1">Address</label>
                  <input
                    type="text"
                    value={address}
                    onChange={(e) => setAddress(e.target.value)}
                    placeholder="Full residential address"
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
              </>
            ) : (
              <>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    College / University *
                  </label>
                  <input
                    required
                    value={collegeUniversity}
                    onChange={(e) => setCollegeUniversity(e.target.value)}
                    placeholder="e.g. Savitribai Phule Pune University"
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Internship Start Date
                  </label>
                  <input
                    type="date"
                    value={internshipStartDate}
                    onChange={(e) => setInternshipStartDate(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Internship End Date
                  </label>
                  <input
                    type="date"
                    value={internshipEndDate}
                    onChange={(e) => setInternshipEndDate(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
                {/* Interns must have an empty text box for salary or stipend */}
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Salary / Stipend
                  </label>
                  <input
                    type="text"
                    value={salaryStipend}
                    onChange={(e) => setSalaryStipend(e.target.value)}
                    placeholder=""
                    aria-label="Intern Salary or Stipend"
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  />
                </div>
              </>
            )}

            {/* Profile Photograph */}
            <div className="sm:col-span-2 lg:col-span-1">
              <label className="block text-xs font-medium text-slate-600 mb-1">
                Profile Photograph
              </label>
              <div className="flex items-center gap-3 rounded-lg border border-slate-300 bg-white px-3 py-2">
                <UserAvatar name={fullName || "Profile"} imageUrl={photoPreviewUrl} size="sm" />
                <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-blue-700 hover:underline">
                  <Upload className="h-3.5 w-3.5" />
                  <span>{photoFile ? photoFile.name : "Choose Photo"}</span>
                  <input
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    className="hidden"
                    onChange={handlePhotoSelect}
                  />
                </label>
                {editingRow?.photo_url && !photoFile && (
                  <button
                    type="button"
                    onClick={() => handleRemovePhoto(editingRow)}
                    className="ml-auto text-[11px] font-medium text-rose-600 hover:underline"
                  >
                    Remove
                  </button>
                )}
              </div>
            </div>

            {/* Upload Documents */}
            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-slate-600 mb-1">
                Upload Documents (PDF, Images, DOC, XLSX — max 10 MB each)
              </label>
              <div className="rounded-lg border border-dashed border-slate-300 bg-white p-3 space-y-2">
                <label className="inline-flex cursor-pointer items-center gap-2 rounded-md border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100">
                  <Upload className="h-3.5 w-3.5" />
                  <span>Select Documents</span>
                  <input
                    type="file"
                    multiple
                    accept=".pdf,.png,.jpg,.jpeg,.webp,.doc,.docx,.txt,.csv,.xlsx,.xls"
                    className="hidden"
                    onChange={handleDocumentsSelect}
                  />
                </label>
                {documentFiles.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {documentFiles.map((f, idx) => (
                      <span
                        key={`${f.name}-${idx}`}
                        className="inline-flex items-center gap-1 rounded bg-blue-50 border border-blue-200 px-2 py-0.5 text-[11px] text-blue-800"
                      >
                        <FileText className="h-3 w-3" />
                        {f.name} ({formatBytes(f.size)})
                        <button
                          type="button"
                          onClick={() =>
                            setDocumentFiles((prev) => prev.filter((_, i) => i !== idx))
                          }
                          className="ml-1 text-blue-600 hover:text-rose-600"
                        >
                          ×
                        </button>
                      </span>
                    ))}
                  </div>
                )}
                {editingRow && editingRow.documents.length > 0 && (
                  <div className="pt-1 border-t border-slate-100 flex flex-wrap gap-1.5">
                    {editingRow.documents.map((doc) => (
                      <span
                        key={doc.id}
                        className="inline-flex items-center gap-1.5 rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-700"
                      >
                        <FileText className="h-3 w-3" />
                        {doc.original_filename}
                        <button
                          type="button"
                          onClick={() => handleDeleteDocument(editingRow, doc)}
                          className="text-rose-600 hover:text-rose-800"
                          title="Delete document"
                        >
                          ×
                        </button>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div className="sm:col-span-2 lg:col-span-3 flex items-center justify-end gap-2 pt-1">
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => {
                  setFormOpen(false);
                  resetForm();
                }}
              >
                Cancel
              </Button>
              <Button type="submit" size="sm" loading={saving}>
                {editingRow
                  ? "Save Profile Changes"
                  : formCategory === "employee"
                    ? "Save Employee"
                    : "Save Intern"}
              </Button>
            </div>
          </form>
        </div>
      )}

      {/* Separate Profile Category Tabs + Search by Name or ID */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setActiveCategory("employee")}
            className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors ${
              activeCategory === "employee"
                ? "bg-navy-900 text-white"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200"
            }`}
          >
            <Briefcase className="h-3.5 w-3.5" />
            Employees ({counts.employee})
          </button>
          <button
            type="button"
            onClick={() => setActiveCategory("intern")}
            className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors ${
              activeCategory === "intern"
                ? "bg-navy-900 text-white"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200"
            }`}
          >
            <GraduationCap className="h-3.5 w-3.5" />
            Interns ({counts.intern})
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="h-3.5 w-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={`Search ${activeCategory === "employee" ? "Employees" : "Interns"} by name or ID...`}
              className="rounded-lg border border-slate-300 bg-white pl-8 pr-3 py-1.5 text-xs w-64 focus:border-blue-500 focus:outline-none"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as "" | "ACTIVE" | "DEACTIVATED")}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
          >
            <option value="">All Status</option>
            <option value="ACTIVE">Active</option>
            <option value="DEACTIVATED">Deactivated</option>
          </select>
        </div>
      </div>

      {/* Category Table */}
      {loading ? (
        <p className="text-xs text-slate-500 py-6 text-center">
          Loading {activeCategory === "employee" ? "employee" : "intern"} profiles...
        </p>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/70 p-8 text-center">
          <p className="text-sm font-medium text-slate-700">
            No {activeCategory === "employee" ? "employees" : "interns"} found
          </p>
          <p className="text-xs text-slate-500 mt-1">
            {searchQuery
              ? "Try clearing your search query or switching categories."
              : `Click "${activeCategory === "employee" ? "Add Employee" : "Add Intern"}" above to create the first profile.`}
          </p>
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs text-slate-500">
              <tr>
                <th className="py-2 pr-4">
                  {activeCategory === "employee" ? "Employee" : "Intern"} &amp; ID
                </th>
                <th className="py-2 pr-4">Contact</th>
                <th className="py-2 pr-4">Department &amp; Designation</th>
                {activeCategory === "employee" ? (
                  <th className="py-2 pr-4">Joining &amp; Monthly Salary</th>
                ) : (
                  <th className="py-2 pr-4">College, Duration &amp; Stipend</th>
                )}
                <th className="py-2 pr-4">Documents</th>
                <th className="py-2 pr-4">Status</th>
                <th className="py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((row) => {
                const isDeactivated = row.status === "DEACTIVATED";
                return (
                  <tr key={row.id} className="hover:bg-slate-50/70">
                    <td className="py-3 pr-4">
                      <div className="flex items-center gap-2.5">
                        <UserAvatar name={row.full_name} imageUrl={row.photo_url} size="sm" />
                        <div>
                          <div className="font-semibold text-slate-900">{row.full_name}</div>
                          <span className="inline-block rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-slate-700">
                            {row.record_code}
                          </span>
                        </div>
                      </div>
                    </td>
                    <td className="py-3 pr-4 text-xs text-slate-600">
                      <div>{row.mobile_number}</div>
                      <div className="text-slate-400">{row.email}</div>
                    </td>
                    <td className="py-3 pr-4 text-xs text-slate-600">
                      <div className="font-medium text-slate-800">{row.designation}</div>
                      <div className="text-slate-400">{row.department}</div>
                    </td>
                    {activeCategory === "employee" ? (
                      <td className="py-3 pr-4 text-xs text-slate-600">
                        <div>Joined: {row.date_of_joining || "—"}</div>
                        <div>Salary: {row.monthly_salary || "—"}</div>
                        {row.address && (
                          <div className="text-[11px] text-slate-400 truncate max-w-[200px]">
                            {row.address}
                          </div>
                        )}
                      </td>
                    ) : (
                      <td className="py-3 pr-4 text-xs text-slate-600">
                        <div className="font-medium text-slate-700">
                          {row.college_university || "—"}
                        </div>
                        <div className="text-[11px] text-slate-500">
                          {row.internship_start_date || "—"} → {row.internship_end_date || "—"}
                        </div>
                        <div className="text-[11px] text-slate-400">
                          Salary / Stipend: {row.salary_stipend || "—"}
                        </div>
                      </td>
                    )}
                    <td className="py-3 pr-4 text-xs text-slate-600">
                      {row.documents.length === 0 ? (
                        <span className="text-slate-400">None</span>
                      ) : (
                        <span className="inline-flex items-center gap-1 rounded bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-700">
                          <FileText className="h-3 w-3" /> {row.documents.length} file(s)
                        </span>
                      )}
                    </td>
                    <td className="py-3 pr-4">
                      <Badge tone={isDeactivated ? "warning" : "success"}>{row.status}</Badge>
                    </td>
                    <td className="py-3 text-right whitespace-nowrap space-x-1">
                      <Button size="sm" variant="ghost" onClick={() => setViewingRow(row)}>
                        <Eye className="h-3.5 w-3.5" /> View
                      </Button>
                      <Button size="sm" variant="outline" onClick={() => openEditForm(row)}>
                        <Edit3 className="h-3.5 w-3.5" /> Edit
                      </Button>
                      <Button
                        size="sm"
                        variant={isDeactivated ? "secondary" : "outline"}
                        onClick={() => handleToggleStatus(row)}
                      >
                        <Power className="h-3.5 w-3.5" />
                        {isDeactivated ? "Activate" : "Deactivate"}
                      </Button>
                      <Button size="sm" variant="danger" onClick={() => handleRemoveProfile(row)}>
                        <Trash2 className="h-3.5 w-3.5" /> Remove
                      </Button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Profile Detail View Panel */}
      {viewingRow && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-2xl max-h-[90vh] overflow-y-auto p-6 space-y-5 bg-white">
            <div className="flex items-start justify-between gap-4">
              <div className="flex items-center gap-4">
                <UserAvatar
                  name={viewingRow.full_name}
                  imageUrl={viewingRow.photo_url}
                  size="xl"
                />
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-lg font-bold text-slate-900">{viewingRow.full_name}</h3>
                    <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs font-semibold text-slate-700">
                      {viewingRow.record_code}
                    </span>
                    <Badge tone={viewingRow.status === "DEACTIVATED" ? "warning" : "success"}>
                      {viewingRow.status}
                    </Badge>
                  </div>
                  <p className="text-xs text-slate-500 mt-1">
                    {viewingRow.profile_category === "employee" ? "Employee Profile" : "Intern Profile"} •{" "}
                    {viewingRow.designation} ({viewingRow.department})
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setViewingRow(null)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                aria-label="Close profile view"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="grid sm:grid-cols-2 gap-3 text-xs rounded-xl border border-slate-200 bg-slate-50 p-4">
              <div>
                <span className="text-slate-400 block">Mobile Number</span>
                <span className="font-medium text-slate-800">{viewingRow.mobile_number}</span>
              </div>
              <div>
                <span className="text-slate-400 block">Email Address</span>
                <span className="font-medium text-slate-800">{viewingRow.email}</span>
              </div>
              <div>
                <span className="text-slate-400 block">Department</span>
                <span className="font-medium text-slate-800">{viewingRow.department}</span>
              </div>
              <div>
                <span className="text-slate-400 block">Designation</span>
                <span className="font-medium text-slate-800">{viewingRow.designation}</span>
              </div>

              {viewingRow.profile_category === "employee" ? (
                <>
                  <div>
                    <span className="text-slate-400 block">Date of Joining</span>
                    <span className="font-medium text-slate-800">
                      {viewingRow.date_of_joining || "—"}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400 block">Monthly Salary</span>
                    <span className="font-medium text-slate-800">
                      {viewingRow.monthly_salary || "—"}
                    </span>
                  </div>
                  <div className="sm:col-span-2">
                    <span className="text-slate-400 block">Address</span>
                    <span className="font-medium text-slate-800">{viewingRow.address || "—"}</span>
                  </div>
                </>
              ) : (
                <>
                  <div className="sm:col-span-2">
                    <span className="text-slate-400 block">College / University</span>
                    <span className="font-medium text-slate-800">
                      {viewingRow.college_university || "—"}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400 block">Internship Start Date</span>
                    <span className="font-medium text-slate-800">
                      {viewingRow.internship_start_date || "—"}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400 block">Internship End Date</span>
                    <span className="font-medium text-slate-800">
                      {viewingRow.internship_end_date || "—"}
                    </span>
                  </div>
                  <div className="sm:col-span-2">
                    <span className="text-slate-400 block">Salary / Stipend</span>
                    <span className="font-medium text-slate-800">
                      {viewingRow.salary_stipend || "—"}
                    </span>
                  </div>
                </>
              )}
            </div>

            <div className="space-y-2">
              <h4 className="text-xs font-semibold text-slate-800">
                Uploaded Documents ({viewingRow.documents.length})
              </h4>
              {viewingRow.documents.length === 0 ? (
                <p className="text-xs text-slate-400">No documents attached.</p>
              ) : (
                <div className="divide-y divide-slate-100 rounded-lg border border-slate-200">
                  {viewingRow.documents.map((doc) => (
                    <div
                      key={doc.id}
                      className="flex items-center justify-between gap-2 px-3 py-2 text-xs"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <FileText className="h-3.5 w-3.5 text-blue-600 shrink-0" />
                        <span className="font-medium text-slate-800 truncate">
                          {doc.original_filename}
                        </span>
                        <span className="text-slate-400 shrink-0">
                          ({formatBytes(doc.file_size_bytes)})
                        </span>
                      </div>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleDownloadDocument(viewingRow, doc)}
                      >
                        <Download className="h-3 w-3" /> Download
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  const target = viewingRow;
                  setViewingRow(null);
                  openEditForm(target);
                }}
              >
                <Edit3 className="h-3.5 w-3.5" /> Edit Details
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setViewingRow(null)}>
                Close
              </Button>
            </div>
          </Card>
        </div>
      )}
    </Card>
  );
}
