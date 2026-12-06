import { useEffect, useState } from "react";
import { requestWhatsAppConnection } from "../services/businessService";

const fields = [
  { name: "phoneNumberId", label: "Phone Number ID", maxLength: 30 },
  { name: "accessToken", label: "Access token", maxLength: 4096 },
  { name: "appSecret", label: "App Secret", maxLength: 32 },
  { name: "verifyToken", label: "Webhook verify token", maxLength: 128 },
];

export default function WhatsAppSettings({ businessId }) {
  const [connection, setConnection] = useState(null);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    requestWhatsAppConnection(businessId, { signal: controller.signal })
      .then(setConnection)
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure.message);
      });
    return () => controller.abort();
  }, [businessId]);

  async function save(event) {
    event.preventDefault();
    const form = event.currentTarget;
    setError("");
    setMessage("");
    setIsSaving(true);
    try {
      // Keep credentials out of persistent browser storage and clear the fields after saving.
      const body = Object.fromEntries(new FormData(form));
      setConnection(await requestWhatsAppConnection(businessId, { method: "PUT", body }));
      form.reset();
      setMessage("Credentials saved. Verify the callback in Meta and subscribe to messages.");
    } catch (failure) {
      setError(failure.message);
    } finally {
      setIsSaving(false);
    }
  }

  async function disconnect() {
    if (!window.confirm("Disconnect WhatsApp for this store? Customers will stop receiving bot replies.")) return;
    setError("");
    setMessage("");
    setIsSaving(true);
    try {
      setConnection(await requestWhatsAppConnection(businessId, { method: "DELETE" }));
      setMessage("WhatsApp disconnected.");
    } catch (failure) {
      setError(failure.message);
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <form className="settings-modal__card settings-modal__form-card" onSubmit={save} autoComplete="off">
      {!connection && !error && <p role="status">Loading WhatsApp settings…</p>}
      {connection?.configured && (
        <>
          <p>Credentials saved for phone number ID {connection.phoneNumberId}.</p>
          <label className="settings-modal__field">
            <span>Meta webhook callback URL</span>
            <input value={connection.callbackUrl} readOnly onFocus={(event) => event.currentTarget.select()} />
          </label>
        </>
      )}
      <p>Use the credentials from your Meta app. Create a verify token of at least 16 characters and enter the same value in Meta’s webhook settings.</p>
      <div className="settings-modal__contact-grid">
        {fields.map(({ name, label, maxLength }) => (
          <label className="settings-modal__field" key={name === "phoneNumberId" ? connection?.phoneNumberId || name : name}>
            <span>{label}</span>
            <input
              name={name}
              type={name === "phoneNumberId" ? "text" : "password"}
              inputMode={name === "phoneNumberId" ? "numeric" : undefined}
              autoComplete={name === "phoneNumberId" ? "off" : "new-password"}
              defaultValue={name === "phoneNumberId" ? connection?.phoneNumberId || "" : undefined}
              maxLength={maxLength}
              spellCheck={false}
              required
              disabled={isSaving}
            />
          </label>
        ))}
      </div>
      {error && <p className="settings-modal__error" role="alert">{error}</p>}
      {message && <p className="settings-modal__success" role="status">{message}</p>}
      <div className="settings-modal__contact-footer">
        {connection?.configured && (
          <button className="settings-modal__action-btn" type="button" disabled={isSaving} onClick={disconnect}>
            Disconnect WhatsApp
          </button>
        )}
        <button className="settings-modal__save-btn" type="submit" disabled={isSaving || !connection}>
          {isSaving ? "Saving…" : "Save credentials"}
        </button>
      </div>
    </form>
  );
}
