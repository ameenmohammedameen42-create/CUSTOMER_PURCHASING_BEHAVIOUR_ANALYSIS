import { useEffect } from "react";

// Buylytics is a vanilla HTML/CSS/JS app served from /app/frontend/public/.
// The React entry point only redirects to the real login page.
function App() {
  useEffect(() => {
    window.location.replace("/login.html");
  }, []);
  return (
    <div data-testid="root-redirect" style={{
      minHeight: "100vh", display: "grid", placeItems: "center",
      background: "linear-gradient(135deg, #1E293B 0%, #2563EB 100%)",
      fontFamily: "Inter, Segoe UI, Arial, sans-serif", color: "#fff",
    }}>
      <div style={{ textAlign: "center" }}>
        <div style={{
          width: 56, height: 56, borderRadius: 14, background: "#2563EB",
          margin: "0 auto 14px", display: "grid", placeItems: "center",
          fontWeight: 700, fontSize: 24,
        }}>B</div>
        <div style={{ fontSize: 22, fontWeight: 700, marginBottom: 6 }}>Buylytics</div>
        <div style={{ opacity: 0.8 }}>Redirecting to sign in…</div>
      </div>
    </div>
  );
}

export default App;
