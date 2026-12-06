import { useRef, useState } from "react";
import { Paperclip, Send } from "lucide-react";

export default function ChatPaymentForm({ paymentRequest, text, isSending, onSendImage }) {
  const [file, setFile] = useState(null);
  const [amount, setAmount] = useState("");
  const [sent, setSent] = useState(false);
  const submissionId = useRef(null);

  async function submitPayment(event) {
    event.preventDefault();
    if (!file || !amount.trim() || isSending) return;

    // Keep the submission ID through retries so one receipt creates one report.
    submissionId.current ??= crypto.randomUUID().replaceAll("-", "");
    const form = event.currentTarget;
    if (await onSendImage(file, { orderId: paymentRequest.orderId, amount, submissionId: submissionId.current })) {
      submissionId.current = null;
      form.reset();
      setFile(null);
      setAmount("");
      setSent(true);
    }
  }

  return (
    <form className="storefront-chat-confirmation storefront-chat-payment" onSubmit={submitPayment}>
      <strong>{text.paymentReceipt} · {paymentRequest.orderNumber}</strong>
      <label className="storefront-chat-payment__upload">
        <Paperclip size={16} aria-hidden="true" />
        <span>{file?.name || text.uploadPaymentReceipt}</span>
        <input
          type="file"
          aria-label={text.uploadPaymentReceipt}
          accept="image/*"
          required
          disabled={isSending}
          onChange={(event) => {
            setFile(event.target.files?.[0] || null);
            setSent(false);
          }}
        />
      </label>
      <label>
        {text.transferAmount}
        <input
          type="text"
          inputMode="decimal"
          value={amount}
          placeholder="2,500.00"
          required
          maxLength={24}
          disabled={isSending}
          onChange={(event) => {
            setAmount(event.target.value);
            setSent(false);
          }}
        />
      </label>
      <div className="storefront-chat-confirmation__actions">
        <button type="submit" disabled={isSending || !file || !amount.trim()}>
          <Send size={15} aria-hidden="true" /> {text.sendPaymentReceipt}
        </button>
      </div>
      {sent && <small role="status">{text.receiptSentForVerification}</small>}
    </form>
  );
}
