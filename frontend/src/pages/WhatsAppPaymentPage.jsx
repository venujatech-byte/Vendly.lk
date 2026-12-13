import PageLoader from "../components/PageLoader";
import { Reveal } from "../components/Motion";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import ChatPaymentForm from "../components/ChatPaymentForm";
import { storefrontText } from "../data/storefrontText";
import { requestWhatsAppPayment } from "../services/publicService";
import { compressUploadImage } from "../utils/compressUploadImage";
import vendlyLogo from "../assets/vendly-logo.png";
import "./StorefrontPage.css";
import "./WhatsAppPaymentPage.css";

export default function WhatsAppPaymentPage() {
  const { storeCode } = useParams();
  const [token] = useState(() => window.location.hash.slice(1));
  const [payment, setPayment] = useState(null);
  const [error, setError] = useState("");
  const [isSending, setIsSending] = useState(false);
  const text = storefrontText(payment?.language);

  useEffect(() => {
    const controller = new AbortController();

    // The fragment keeps the private payment token out of server request URLs.
    requestWhatsAppPayment(token, undefined, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setPayment(result);
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure.message);
      });
    return () => controller.abort();
  }, [token]);

  async function sendReceipt(file, { amount, submissionId }) {
    setError("");
    setIsSending(true);
    try {
      const { url } = await compressUploadImage(file);
      await requestWhatsAppPayment(token, { image: url, amount, submissionId });
      return true;
    } catch (failure) {
      setError(failure.message);
      return false;
    } finally {
      setIsSending(false);
    }
  }

  if (!error && !payment) return <PageLoader fullScreen label="Loading your order…" />;

  const bank = payment?.bankDetails;
  const balance = new Intl.NumberFormat("en-LK", {
    style: "currency", currency: "LKR",
  }).format((payment?.balanceAmountMinor || 0) / 100);

  return (
    <Reveal as="main" effect="fade" className="storefront whatsapp-payment">
      <Reveal position={1} className="whatsapp-payment__body">
        <img className="whatsapp-payment__logo" src={vendlyLogo} alt="Vendly.lk" width="106" />
        <h1>{text.bankTransferDetails}</h1>
        {error && <p role="alert">{error}</p>}
        {payment && (
          <>
            <p>{text.orderNumber} {payment.orderNumber} · {balance} remaining</p>
            <div className="storefront-chat-confirmation whatsapp-payment__bank">
              <dl>
                {[
                  [text.bankName, bank.bankName],
                  [text.branch, bank.branch],
                  [text.accountName, bank.accountName],
                  [text.accountNumber, bank.accountNumber],
                ].filter(([, value]) => value).map(([label, value]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
              {bank.instructions && <p>{bank.instructions}</p>}
              <p>{payment.paymentMethod === "deposit"
                ? "Transfer the agreed amount. Pay the remaining balance to the courier."
                : "Transfer the remaining order balance."}</p>
            </div>
            <ChatPaymentForm
              paymentRequest={payment}
              text={text}
              isSending={isSending}
              onSendImage={sendReceipt}
            />
          </>
        )}
        <Link to={`/s/${encodeURIComponent(storeCode)}#contact`}>Contact the seller</Link>
      </Reveal>
    </Reveal>
  );
}
