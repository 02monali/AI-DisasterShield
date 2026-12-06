import { useState } from "react";
import { useAuth } from "@clerk/react";
import { Image, LoaderCircle } from "lucide-react";
import { toast } from "sonner";
import { API, apiRequest, messageFromError } from "../lib/api";

export const EvidenceButton = ({ fileId, testId }) => {
  const { getToken } = useAuth();
  const [loading, setLoading] = useState(false);
  if (!fileId) return null;
  const open = async () => {
    setLoading(true);
    try {
      const token = await getToken();
      const response = await fetch(`${API}/files/${fileId}/download`, { headers: { Authorization: `Bearer ${token}` } });
      if (!response.ok) throw new Error("Evidence could not be opened.");
      const url = URL.createObjectURL(await response.blob());
      window.open(url, "_blank", "noopener,noreferrer");
      window.setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (error) { toast.error(messageFromError(error)); }
    finally { setLoading(false); }
  };
  return <button type="button" className="evidence-button" data-testid={testId} onClick={open} disabled={loading}>{loading ? <LoaderCircle className="spin-icon" size={14} /> : <Image size={14} />} View evidence</button>;
};

export const DeleteEvidenceButton = ({ fileId, testId, onDeleted }) => {
  const { getToken } = useAuth();
  const [loading, setLoading] = useState(false);
  if (!fileId) return null;
  const remove = async () => {
    const confirmed = window.confirm("Delete this evidence from all application access? This action is audited and cannot be undone in AI DisasterShield.");
    if (!confirmed) return;
    setLoading(true);
    try {
      await apiRequest(getToken, "delete", `/files/${fileId}`);
      toast.success("Evidence access deleted and recorded in the audit log.");
      await onDeleted?.();
    } catch (error) { toast.error(messageFromError(error)); }
    finally { setLoading(false); }
  };
  return <button type="button" className="delete-evidence-button" data-testid={testId} onClick={remove} disabled={loading}>{loading ? <LoaderCircle className="spin-icon" size={14} /> : null}{loading ? "Deleting…" : "Delete evidence"}</button>;
};