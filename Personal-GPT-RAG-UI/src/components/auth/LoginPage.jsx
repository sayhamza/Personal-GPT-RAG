import React, { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { FiArrowLeft, FiEye, FiEyeOff, FiKey, FiLock, FiMail, FiShield, FiUser } from "react-icons/fi";
import config from "../../config";
import useAuthStore from "../../store/authStore";

const pathToView = { "/login": "login", "/register": "register", "/forgot-password": "forgot", "/verify-otp": "forgot-otp", "/reset-password": "reset" };

// Views: "login" | "register" | "verify-otp" | "forgot" | "forgot-otp" | "reset"
export default function LoginPage({ initialView }) {
  const navigate = useNavigate();
  const location = useLocation();
  const [view, setView] = useState(initialView || pathToView[location.pathname] || "login");
  const [showPassword, setShowPassword] = useState(false);
  const [successMsg, setSuccessMsg] = useState("");
  const [googleReady, setGoogleReady] = useState(false);
  const googleBtnRef = useRef(null);
  const [form, setForm] = useState({
    login: "",
    email: "",
    username: "",
    password: "",
    fullName: "",
    newPassword: "",
  });
  const [otpDigits, setOtpDigits] = useState(["", "", "", "", "", ""]);
  const [resendCooldown, setResendCooldown] = useState(0);
  const [forgotEmail, setForgotEmail] = useState("");
  const otpRefs = useRef([]);

  const [confirmPassword, setConfirmPassword] = useState("");
  const [resetOtp, setResetOtp] = useState("");

  const {
    loginUser,
    registerUser,
    verifyOtpCode,
    resendOtpCode,
    googleLogin,
    sendResetOtp,
    verifyResetOtpCode,
    resetPasswordWithOtp,
    pendingVerification,
    clearPendingVerification,
    error,
    clearError,
    isLoading,
  } = useAuthStore();

  // Sync pendingVerification state to view
  useEffect(() => {
    if (pendingVerification) setView("verify-otp");
  }, [pendingVerification]);

  
  // Load Google Identity Services SDK
  const renderGoogleButton = useCallback(() => {
    if (!window.google?.accounts || !googleBtnRef.current) return;
    // Clear any previous render
    googleBtnRef.current.innerHTML = "";
    window.google.accounts.id.renderButton(googleBtnRef.current, {
      type: "standard",
      theme: "outline",
      size: "large",
      text: "continue_with",
      width: googleBtnRef.current.offsetWidth || 320,
    });
  }, []);

  useEffect(() => {
    const clientId = config.GOOGLE_CLIENT_ID;
    if (!clientId) return;

    const initGoogle = () => {
      if (!window.google?.accounts) return;
      window.google.accounts.id.initialize({
        client_id: clientId,
        callback: (res) => {
          if (res.credential) googleLogin(res.credential).catch(() => {});
        },
        ux_mode: "popup",
      });
      setGoogleReady(true);
      renderGoogleButton();
    };

    if (!document.getElementById("gsi-script")) {
      const s = document.createElement("script");
      s.id = "gsi-script";
      s.src = "https://accounts.google.com/gsi/client";
      s.async = true;
      s.defer = true;
      s.onload = initGoogle;
      document.head.appendChild(s);
    } else if (window.google?.accounts) {
      initGoogle();
    }
  }, [googleLogin, renderGoogleButton]);

  // Re-render Google button when view changes (ref target changes)
  useEffect(() => {
    if (googleReady) renderGoogleButton();
  }, [view, googleReady, renderGoogleButton]);

  // Resend cooldown
  useEffect(() => {
    if (resendCooldown <= 0) return;
    const t = setTimeout(() => setResendCooldown((c) => c - 1), 1000);
    return () => clearTimeout(t);
  }, [resendCooldown]);

  // Ã¢â€â‚¬Ã¢â€â‚¬ Handlers Ã¢â€â‚¬Ã¢â€â‚¬
  const handleGoogleClick = () => {
    if (window.google?.accounts) {
      window.google.accounts.id.prompt((notification) => {
        // If One Tap is suppressed, the renderButton is already visible as fallback
        if (notification.isNotDisplayed() || notification.isSkippedMoment()) {
          renderGoogleButton();
        }
      });
    }
  };

  const handleChange = (e) => {
    setForm((f) => ({ ...f, [e.target.name]: e.target.value }));
    if (error) clearError();
    setSuccessMsg("");
  };

  const handleLogin = async (e) => {
    e.preventDefault();
    try {
      await loginUser({ login: form.login, password: form.password });
    } catch { /* error in store */ }
  };

  const handleRegister = async (e) => {
    e.preventDefault();
    try {
      await registerUser({
        email: form.email,
        username: form.username,
        password: form.password,
        fullName: form.fullName,
      });
    } catch { /* error in store */ }
  };

  const handleForgotSubmit = async (e) => {
    e.preventDefault();
    try {
      await sendResetOtp({ email: forgotEmail });
      setSuccessMsg("Reset code sent! Check your email.");
      setResendCooldown(10);
      setView("forgot-otp");
      navigate("/verify-otp", { replace: true });
    } catch { /* error in store */ }
  };

  const handleForgotOtpSubmit = async (e) => {
    e.preventDefault();
    const otp = otpDigits.join("");
    if (otp.length !== 6) return;
    try {
      await verifyResetOtpCode({ email: forgotEmail, otp });
      setResetOtp(otp);
      setOtpDigits(["", "", "", "", "", ""]);
      setSuccessMsg("");
      setView("reset");
      navigate("/reset-password", { replace: true });
    } catch { /* error in store */ }
  };

  const handleResetSubmit = async (e) => {
    e.preventDefault();
    if (form.newPassword !== confirmPassword) {
      clearError();
      useAuthStore.setState({ error: "Passwords do not match" });
      return;
    }
    try {
      await resetPasswordWithOtp({ email: forgotEmail, otp: resetOtp, newPassword: form.newPassword });
      setSuccessMsg("Password reset successfully! You can now sign in.");
      setResetOtp("");
      setConfirmPassword("");
      setView("login");
      navigate("/login", { replace: true });
    } catch { /* error in store */ }
  };

  const handleVerifyOtp = async (e) => {
    e.preventDefault();
    const otp = otpDigits.join("");
    if (otp.length !== 6) return;
    try {
      await verifyOtpCode({ email: pendingVerification, otp });
      if (form.login || form.username) {
        await loginUser({ login: form.login || form.username, password: form.password });
      } else {
        setSuccessMsg("Email verified! You can now sign in.");
        setView("login");
        navigate("/login", { replace: true });
      }
    } catch { /* error in store */ }
  };

  const handleResendOtp = async () => {
    const email = pendingVerification || forgotEmail;
    try {
      if (view === "forgot-otp") await sendResetOtp({ email });
      else await resendOtpCode({ email });
      setResendCooldown(10);
    } catch { /* error in store */ }
  };

  // OTP helpers
  const handleOtpChange = (idx, value) => {
    if (!/^\d*$/.test(value)) return;
    const d = [...otpDigits];
    d[idx] = value.slice(-1);
    setOtpDigits(d);
    if (error) clearError();
    if (value && idx < 5) otpRefs.current[idx + 1]?.focus();
  };
  const handleOtpKeyDown = (idx, e) => {
    if (e.key === "Backspace" && !otpDigits[idx] && idx > 0) otpRefs.current[idx - 1]?.focus();
  };
  const handleOtpPaste = (e) => {
    const p = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 6);
    if (p.length === 6) { setOtpDigits(p.split("")); otpRefs.current[5]?.focus(); e.preventDefault(); }
  };

  const viewToPath = { login: "/login", register: "/register", forgot: "/forgot-password", "forgot-otp": "/verify-otp", reset: "/reset-password" };

  const goTo = (v) => {
    setView(v);
    clearError();
    setSuccessMsg("");
    setOtpDigits(["", "", "", "", "", ""]);
    setShowPassword(false);
    if (viewToPath[v]) navigate(viewToPath[v], { replace: true });
  };

  // Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â
  // VERIFY OTP VIEW
  // Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â
  if (view === "verify-otp" && pendingVerification) {
    return (
      <PageWrapper>
        <Card icon={FiShield} title="Verify Your Email"
          subtitle={<>Enter the 6-digit code sent to <span className="text-emerald-400 font-medium break-all">{pendingVerification}</span></>}>
          <form onSubmit={handleVerifyOtp} className="space-y-5">
            <OtpRow digits={otpDigits} refs={otpRefs} onChange={handleOtpChange}
              onKeyDown={handleOtpKeyDown} onPaste={handleOtpPaste} />
            <ErrorAlert error={error} />
            <SubmitBtn loading={isLoading} disabled={otpDigits.join("").length !== 6}>
              Verify Email
            </SubmitBtn>
          </form>
          <div className="mt-5 flex flex-col sm:flex-row items-center justify-between gap-3">
            <ResendBtn cooldown={resendCooldown} onClick={handleResendOtp} />
            <button onClick={() => { goTo("login"); clearPendingVerification?.(); }}
              className="text-gray-400 hover:text-gray-200 text-sm transition-colors">
              ← Back to login
            </button>
          </div>
        </Card>
      </PageWrapper>
    );
  }

   if (view === "forgot") {
    return (
      <PageWrapper>
        <Card icon={FiKey} title="Forgot Password?" subtitle="We'll send a 6-digit reset code to your email">
          <BackBtn onClick={() => goTo("login")} />
          <form onSubmit={handleForgotSubmit} className="space-y-4">
            <Field icon={FiMail} label="Email Address" type="email" value={forgotEmail}
              onChange={(e) => { setForgotEmail(e.target.value); if (error) clearError(); }}
              placeholder="you@example.com" required />
            <ErrorAlert error={error} />
            <SubmitBtn loading={isLoading}>Send Reset Code</SubmitBtn>
          </form>
        </Card>
      </PageWrapper>
    );
  }

  // Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â
  // FORGOT OTP VIEW (Step 2: Verify OTP)
  // Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â
  if (view === "forgot-otp") {
    return (
      <PageWrapper>
        <Card icon={FiShield} title="Verify Reset Code"
          subtitle={<>Enter the 6-digit code sent to <span className="text-emerald-400 font-medium break-all">{forgotEmail}</span></>}>
          <BackBtn onClick={() => goTo("forgot")} />
          <form onSubmit={handleForgotOtpSubmit} className="space-y-5">
            <OtpRow digits={otpDigits} refs={otpRefs} onChange={handleOtpChange}
              onKeyDown={handleOtpKeyDown} onPaste={handleOtpPaste} />
            <ErrorAlert error={error} />
            <SubmitBtn loading={isLoading} disabled={otpDigits.join("").length !== 6}>
              Verify Code
            </SubmitBtn>
          </form>
          <div className="mt-5 flex flex-col sm:flex-row items-center justify-between gap-3">
            <ResendBtn cooldown={resendCooldown} onClick={handleResendOtp} />
            <button onClick={() => goTo("login")}
              className="text-gray-400 hover:text-gray-200 text-sm transition-colors">
               Back to login
            </button>
          </div>
        </Card>
      </PageWrapper>
    );
  }

  // Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â
  // RESET PASSWORD VIEW (Step 3: Set New Password)
  // Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â
  if (view === "reset") {
    return (
      <PageWrapper>
        <Card icon={FiLock} title="Set New Password"
          subtitle="Create a strong new password for your account">
          <BackBtn onClick={() => goTo("forgot-otp")} />
          <form onSubmit={handleResetSubmit} className="space-y-5">
            <div>
              <label className="block text-sm text-gray-300 mb-1.5 font-medium">New Password</label>
              <div className="relative">
                <FiLock className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500" />
                <input type={showPassword ? "text" : "password"} name="newPassword"
                  value={form.newPassword} onChange={handleChange}
                  required minLength={8} placeholder="Type your password here"
                  className="w-full pl-10 pr-10 py-3 bg-gray-900/60 border border-gray-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-500/20 transition-all" />
                <button type="button" onClick={() => setShowPassword(!showPassword)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-500 hover:text-gray-300 transition-colors">
                  {showPassword ? <FiEyeOff size={16} /> : <FiEye size={16} />}
                </button>
              </div>
              <p className="text-xs text-gray-500 mt-1">Minimum 8 characters</p>
            </div>
            <div>
              <label className="block text-sm text-gray-300 mb-1.5 font-medium">Confirm Password</label>
              <div className="relative">
                <FiLock className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500" />
                <input type={showPassword ? "text" : "password"}
                  value={confirmPassword} onChange={(e) => { setConfirmPassword(e.target.value); if (error) clearError(); }}
                  required minLength={8} placeholder="Type your password here"
                  className="w-full pl-10 pr-10 py-3 bg-gray-900/60 border border-gray-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-500/20 transition-all" />
              </div>
            </div>
            <ErrorAlert error={error} />
            <SubmitBtn loading={isLoading} disabled={form.newPassword.length < 8 || confirmPassword.length < 8}>
              Reset Password
            </SubmitBtn>
          </form>
        </Card>
      </PageWrapper>
    );
  }

  // Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â
  // REGISTER VIEW
  // Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â
  if (view === "register") {
    return (
      <PageWrapper>
        <Card icon={FiUser} title="Create Account" subtitle="Join Personal-GPT">
          {/* Google */}
          <GoogleBtn ready={googleReady} onClick={handleGoogleClick} btnRef={googleBtnRef} />
          <Divider />

          <form onSubmit={handleRegister} className="space-y-4">
            <Field icon={FiUser} label="Full Name" name="fullName" value={form.fullName}
              onChange={handleChange} placeholder="John Doe" />
            <Field icon={FiMail} label="Email" name="email" type="email" value={form.email}
              onChange={handleChange} placeholder="you@example.com" required />
            <Field icon={FiUser} label="Username" name="username" value={form.username}
              onChange={handleChange} placeholder="johndoe" required minLength={3} pattern="^[a-zA-Z0-9_]+$" />
            <div>
              <label className="block text-sm text-gray-300 mb-1.5 font-medium">Password</label>
              <div className="relative">
                <FiLock className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500" />
                <input type={showPassword ? "text" : "password"} name="password"
                  value={form.password} onChange={handleChange}
                  required minLength={8} placeholder="Type your password here"
                  className="w-full pl-10 pr-10 py-3 bg-gray-900/60 border border-gray-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-500/20 transition-all" />
                <button type="button" onClick={() => setShowPassword(!showPassword)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-500 hover:text-gray-300 transition-colors">
                  {showPassword ? <FiEyeOff size={16} /> : <FiEye size={16} />}
                </button>
              </div>
              <p className="text-xs text-gray-500 mt-1">Min 8 chars, 1 uppercase, 1 lowercase, 1 digit</p>
            </div>
            <ErrorAlert error={error} />
            <SubmitBtn loading={isLoading}>Create Account</SubmitBtn>
          </form>

          <div className="mt-6 text-center text-sm">
            <span className="text-gray-400">Already have an account? </span>
            <button onClick={() => goTo("login")}
              className="text-emerald-400 hover:text-emerald-300 font-semibold transition-colors">
              Sign in
            </button>
          </div>
        </Card>
      </PageWrapper>
    );
  }

   return (
    <PageWrapper>
      <Card icon={FiLock} title="Personal-GPT" subtitle="Sign in to continue">
        {/* Google Sign-In */}
        <GoogleBtn ready={googleReady} onClick={handleGoogleClick} btnRef={googleBtnRef} />
        <Divider />

        <form onSubmit={handleLogin} className="space-y-4">
          <SuccessAlert msg={successMsg} />
          <Field icon={FiMail} label="Email or Username" name="login" value={form.login}
            onChange={handleChange} placeholder="Email or username" required />

          {/* Password with forgot link */}
          <div>
            <label className="block text-sm text-gray-300 mb-1.5 font-medium">Password</label>
            <div className="relative">
              <FiLock className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500" />
              <input type={showPassword ? "text" : "password"} name="password"
                value={form.password} onChange={handleChange}
                required minLength={8} placeholder="Type your password here"
                className="w-full pl-10 pr-10 py-3 bg-gray-900/60 border border-gray-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-500/20 transition-all" />
              <button type="button" onClick={() => setShowPassword(!showPassword)}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-500 hover:text-gray-300 transition-colors">
                {showPassword ? <FiEyeOff size={16} /> : <FiEye size={16} />}
              </button>
            </div>
            <div className="flex justify-end mt-1.5">
              <button type="button" onClick={() => goTo("forgot")}
                className="text-xs text-emerald-400 hover:text-emerald-300 font-medium transition-colors">
                Forgot password?
              </button>
            </div>
          </div>

          <ErrorAlert error={error} />
          <SubmitBtn loading={isLoading}>Sign In</SubmitBtn>
        </form>

        <div className="mt-6 text-center text-sm">
          <span className="text-gray-400">Don't have an account? </span>
          <button onClick={() => goTo("register")}
            className="text-emerald-400 hover:text-emerald-300 font-semibold transition-colors">
            Register
          </button>
        </div>
      </Card>

      <p className="text-center text-xs text-gray-600 mt-6">
        Secured with end-to-end encryption
      </p>
    </PageWrapper>
  );
}


// Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â
// Shared UI Components
// Ã¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€ÂÃ¢â€Â

function PageWrapper({ children }) {
  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-gray-950 via-gray-900 to-gray-950 px-4 py-8 sm:px-6">
      <div className="w-full max-w-[420px]">{children}</div>
    </div>
  );
}

function Card({ icon: Icon, title, subtitle, children }) {
  return (
    <>
      <div className="text-center mb-6 sm:mb-8">
        <div className="inline-flex items-center justify-center w-14 h-14 sm:w-16 sm:h-16 rounded-2xl bg-emerald-600/15 border border-emerald-500/25 mb-4">
          <Icon className="w-7 h-7 sm:w-8 sm:h-8 text-emerald-400" />
        </div>
        <h1 className="text-xl sm:text-2xl font-bold text-white">{title}</h1>
        {subtitle && <p className="text-gray-400 text-sm sm:text-base mt-1.5 px-4">{subtitle}</p>}
      </div>
      <div className="bg-gray-800/60 backdrop-blur-sm border border-gray-700/50 rounded-2xl p-6 sm:p-8 shadow-2xl shadow-black/20">
        {children}
      </div>
    </>
  );
}

function Divider() {
  return (
    <div className="relative my-5">
      <div className="absolute inset-0 flex items-center">
        <div className="w-full border-t border-gray-700/60" />
      </div>
      <div className="relative flex justify-center">
        <span className="bg-gray-800/60 px-3 text-xs text-gray-500 uppercase tracking-wider">or</span>
      </div>
    </div>
  );
}

function GoogleBtn({ ready, onClick, btnRef }) {
  return (
    <div className="w-full">
      {/* Native Google-rendered button container */}
      <div ref={btnRef} className="w-full flex justify-center" style={{ minHeight: 44 }} />
      {/* Fallback custom button (only visible if native hasn't rendered yet) */}
      {!ready && (
        <button type="button" onClick={onClick} disabled={!ready}
          className="w-full flex items-center justify-center gap-3 py-3 px-4 bg-white hover:bg-gray-100 active:bg-gray-200 disabled:opacity-50 disabled:cursor-not-allowed rounded-xl text-gray-800 font-medium text-sm transition-all shadow-sm border border-gray-200">
          <svg width="18" height="18" viewBox="0 0 18 18" xmlns="http://www.w3.org/2000/svg">
            <path d="M17.64 9.2c0-.637-.057-1.251-.164-1.84H9v3.481h4.844a4.14 4.14 0 01-1.796 2.716v2.259h2.908c1.702-1.567 2.684-3.875 2.684-6.615z" fill="#4285F4"/>
            <path d="M9 18c2.43 0 4.467-.806 5.956-2.18l-2.908-2.259c-.806.54-1.837.86-3.048.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332A8.997 8.997 0 009 18z" fill="#34A853"/>
            <path d="M3.964 10.71A5.41 5.41 0 013.682 9c0-.593.102-1.17.282-1.71V4.958H.957A8.996 8.996 0 000 9c0 1.452.348 2.827.957 4.042l3.007-2.332z" fill="#FBBC05"/>
            <path d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0A8.997 8.997 0 00.957 4.958L3.964 7.29C4.672 5.163 6.656 3.58 9 3.58z" fill="#EA4335"/>
          </svg>
          Continue with Google
        </button>
      )}
    </div>
  );
}

function Field({ icon: Icon, label, name, type = "text", value, onChange, placeholder, required, minLength, pattern }) {
  return (
    <div>
      <label className="block text-sm text-gray-300 mb-1.5 font-medium">{label}</label>
      <div className="relative">
        <Icon className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500" />
        <input type={type} name={name} value={value} onChange={onChange}
          placeholder={placeholder} required={required} minLength={minLength} pattern={pattern}
          className="w-full pl-10 pr-4 py-3 bg-gray-900/60 border border-gray-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-500/20 transition-all" />
      </div>
    </div>
  );
}

function OtpRow({ digits, refs, onChange, onKeyDown, onPaste }) {
  return (
    <div className="flex justify-center gap-2 sm:gap-3" onPaste={onPaste}>
      {digits.map((digit, idx) => (
        <input key={idx} ref={(el) => (refs.current[idx] = el)}
          type="text" inputMode="numeric" maxLength={1} value={digit}
          onChange={(e) => onChange(idx, e.target.value)}
          onKeyDown={(e) => onKeyDown(idx, e)}
          className="w-10 h-12 sm:w-12 sm:h-14 text-center text-lg sm:text-xl font-bold bg-gray-900/60 border border-gray-600 rounded-lg text-white focus:outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-500/30 transition-all" />
      ))}
    </div>
  );
}

function SubmitBtn({ loading, disabled, children }) {
  return (
    <button type="submit" disabled={disabled || loading}
      className="w-full py-3 bg-emerald-600 hover:bg-emerald-500 active:bg-emerald-700 disabled:opacity-50 disabled:cursor-not-allowed rounded-xl text-white font-semibold transition-all shadow-lg shadow-emerald-900/25 flex items-center justify-center gap-2">
      {loading && (
        <svg className="animate-spin h-4 w-4" viewBox="0 0 24 24">
          <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
          <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
        </svg>
      )}
      {children}
    </button>
  );
}

function ErrorAlert({ error }) {
  if (!error) return null;
  return (
    <div className="bg-red-900/30 border border-red-700/50 rounded-xl px-4 py-2.5 text-red-300 text-sm">
      {error}
    </div>
  );
}

function SuccessAlert({ msg }) {
  if (!msg) return null;
  return (
    <div className="bg-emerald-900/30 border border-emerald-700/50 rounded-xl px-4 py-2.5 text-emerald-300 text-sm">
      {msg}
    </div>
  );
}

function BackBtn({ onClick }) {
  return (
    <button onClick={onClick}
      className="flex items-center gap-1.5 text-gray-400 hover:text-gray-200 text-sm transition-colors mb-5">
      <FiArrowLeft size={14} /> Back
    </button>
  );
}

function ResendBtn({ cooldown, onClick }) {
  return (
    <button onClick={onClick} disabled={cooldown > 0}
      className="text-emerald-400 hover:text-emerald-300 disabled:text-gray-500 disabled:cursor-not-allowed text-sm font-medium transition-colors">
      {cooldown > 0 ? `Resend in ${cooldown}s` : "Resend Code"}
    </button>
  );
}
