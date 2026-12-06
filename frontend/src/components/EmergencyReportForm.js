import { useState } from "react";
import { useAuth } from "@clerk/react";
import { Camera, Crosshair, MapPin, Send, X } from "lucide-react";
import { toast } from "sonner";
import { apiRequest, messageFromError } from "../lib/api";

const initial = { disaster_type: "Flood", description: "", location_name: "", latitude: "", longitude: "", severity: "High" };

export const EmergencyReportForm = ({ onClose, onCreated }) => {
  const { getToken } = useAuth();
  const [form, setForm] = useState(initial);
  const [photo, setPhoto] = useState(null);
  const [loading, setLoading] = useState(false);
  const [created, setCreated] = useState(null);
  const [coordinatesConfirmed, setCoordinatesConfirmed] = useState(false);
  const set = (key, value) => {
    if (key === "latitude" || key === "longitude") setCoordinatesConfirmed(false);
    setForm((current) => ({ ...current, [key]: value }));
  };

  const locate = () => {
    if (!navigator.geolocation) return toast.error("Location access is not supported by this browser.");
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => { setForm((current) => ({ ...current, latitude: coords.latitude.toFixed(6), longitude: coords.longitude.toFixed(6) })); setCoordinatesConfirmed(true); toast.success("Device coordinates added and confirmed."); },
      () => toast.error("Location permission was not granted. Enter coordinates manually."),
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };

  const submit = async (event) => {
    event.preventDefault();
    if (!coordinatesConfirmed) return toast.error("Confirm that the coordinates match the reported location.");
    setLoading(true);
    try {
      const payload = new FormData();
      Object.entries(form).forEach(([key, value]) => payload.append(key, value));
      if (photo) payload.append("photo", photo);
      const { data } = await apiRequest(getToken, "post", "/incidents", payload);
      setCreated(data);
      onCreated?.(data);
      toast.success(`Incident ${data.id} submitted securely.`);
    } catch (error) {
      toast.error(messageFromError(error));
    } finally { setLoading(false); }
  };

  if (created) return (
    <div className="report-success" data-testid="incident-submission-confirmation">
      <span className="success-radar"><Send size={28} /></span>
      <span className="eyebrow">REPORT RECEIVED</span>
      <h2>Incident logged successfully</h2>
      <p>Your unique tracking ID is:</p>
      <strong data-testid="incident-created-id">{created.id}</strong>
      <p className="muted">Status: Reported. This does not confirm rescue dispatch. Follow verified local authority instructions.</p>
      <button className="primary-button" data-testid="incident-confirmation-close-button" onClick={onClose}>Return to dashboard</button>
    </div>
  );

  return (
    <form className="report-form" onSubmit={submit} data-testid="incident-report-form">
      <div className="form-header"><div><span className="eyebrow">SECURE FIELD REPORT</span><h2>Report an emergency</h2></div>{onClose && <button type="button" className="icon-button" data-testid="incident-form-close-button" onClick={onClose} aria-label="Close"><X /></button>}</div>
      <div className="form-grid">
        <label>Disaster type<select data-testid="incident-category-select" value={form.disaster_type} onChange={(e) => set("disaster_type", e.target.value)}>{["Flood", "Landslide", "Extreme Rainfall", "Infrastructure Damage", "Other"].map((item) => <option key={item}>{item}</option>)}</select></label>
        <label>Severity<select data-testid="incident-severity-select" value={form.severity} onChange={(e) => set("severity", e.target.value)}>{["Low", "Moderate", "High", "Critical"].map((item) => <option key={item}>{item}</option>)}</select></label>
        <label className="full">Description<textarea data-testid="incident-desc-textarea" required minLength={10} maxLength={1500} value={form.description} onChange={(e) => set("description", e.target.value)} placeholder="Describe what you can safely observe. Do not enter hazardous areas." /></label>
        <label className="full">Location name<div className="input-icon"><MapPin size={17} /><input data-testid="incident-location-input" required value={form.location_name} onChange={(e) => set("location_name", e.target.value)} placeholder="Street, landmark, ward or locality" /></div></label>
        <label>Latitude<input data-testid="incident-lat-input" required type="number" step="any" min="-90" max="90" value={form.latitude} onChange={(e) => set("latitude", e.target.value)} /></label>
        <label>Longitude<input data-testid="incident-lng-input" required type="number" step="any" min="-180" max="180" value={form.longitude} onChange={(e) => set("longitude", e.target.value)} /></label>
      </div>
      <button type="button" className="secondary-button full-button" data-testid="incident-autofill-geo-btn" onClick={locate}><Crosshair size={17} /> Use my device location</button>
      <label className="coordinate-confirmation"><input data-testid="incident-coordinate-confirmation" type="checkbox" required checked={coordinatesConfirmed} onChange={(e) => setCoordinatesConfirmed(e.target.checked)} /> <span>I confirm these coordinates match the reported location.</span></label>
      <label className="file-zone" data-testid="incident-photo-zone"><Camera size={22} /><span>{photo ? photo.name : "Add incident photo (JPG, PNG or WEBP • max 8 MB)"}</span><input data-testid="incident-photo-upload-input" type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => setPhoto(e.target.files?.[0] || null)} /></label>
      <button className="primary-button full-button" data-testid="incident-submit-btn" disabled={loading}>{loading ? <><span className="loader small" /> Submitting securely…</> : <><Send size={17} /> Submit incident report</>}</button>
      <p className="safety-note" data-testid="report-safety-note">Do not put yourself at risk to collect details or photos. This report is not a rescue dispatch confirmation.</p>
    </form>
  );
};