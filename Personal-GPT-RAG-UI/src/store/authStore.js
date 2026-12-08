import { create } from "zustand";
import { forgotPassword, getCurrentUser, googleAuth, login, logout, register, resendOtp, resetPassword, verifyOtp, verifyResetOtp } from "../services/api";
import { parseApiError } from "../services/errorHandler";

/** Extract a renderable error string from an axios error response */
function extractError(err, fallback = "An error occurred") {
  const parsed = parseApiError(err, fallback);
  return parsed.message;
}

const useAuthStore = create((set, get) => ({
  // ── State ──
  user: null,
  isAuthenticated: false,
  isLoading: true, // true until initial check completes
  error: null,
  pendingVerification: null, // email awaiting OTP verification

  // ── Actions ──

  /** Check if user is already logged in (on app load) */
  checkAuth: async () => {
    try {
      const user = await getCurrentUser();
      if (user && !user.is_verified) {
        set({ user: null, isAuthenticated: false, isLoading: false, pendingVerification: user.email });
        return;
      }
      set({ user, isAuthenticated: true, isLoading: false, error: null });
    } catch {
      set({ user: null, isAuthenticated: false, isLoading: false, error: null });
    }
  },

  /** Login with email/username + password */
  loginUser: async ({ login: loginStr, password }) => {
    set({ error: null, isLoading: true });
    try {
      const data = await login({ login: loginStr, password });
      // If user is not verified, redirect to OTP verification
      if (data.user && !data.user.is_verified) {
        set({ pendingVerification: data.user.email, isLoading: false });
        return data;
      }
      set({ user: data.user, isAuthenticated: true, isLoading: false });
      return data;
    } catch (err) {
      const msg = extractError(err, "Login failed");
      set({ error: msg, isLoading: false });
      throw err;
    }
  },

  /** Register a new account */
  registerUser: async ({ email, username, password, fullName }) => {
    set({ error: null, isLoading: true });
    try {
      const user = await register({ email, username, password, fullName });
      // After registration, user needs OTP verification
      set({ pendingVerification: email, isLoading: false });
      return user;
    } catch (err) {
      const msg = extractError(err, "Registration failed");
      set({ error: msg, isLoading: false });
      throw err;
    }
  },

  /** Verify email with OTP */
  verifyOtpCode: async ({ email, otp }) => {
    set({ error: null, isLoading: true });
    try {
      await verifyOtp({ email, otp });
      set({ pendingVerification: null, isLoading: false });
      return true;
    } catch (err) {
      const msg = extractError(err, "Verification failed");
      set({ error: msg, isLoading: false });
      throw err;
    }
  },

  /** Resend OTP */
  resendOtpCode: async ({ email }) => {
    set({ error: null });
    try {
      await resendOtp({ email });
      return true;
    } catch (err) {
      const msg = extractError(err, "Failed to resend OTP");
      set({ error: msg });
      throw err;
    }
  },

  /** Google OAuth login */
  googleLogin: async (credential) => {
    set({ error: null, isLoading: true });
    try {
      const data = await googleAuth({ credential });
      set({ user: data.user, isAuthenticated: true, isLoading: false });
      return data;
    } catch (err) {
      const msg = extractError(err, "Google login failed");
      set({ error: msg, isLoading: false });
      throw err;
    }
  },

  /** Logout */
  logoutUser: async ({ skipApi = false } = {}) => {
    if (!skipApi) {
      try {
        await logout();
      } catch {
        // Ignore – clear local state regardless
      }
    }
    set({ user: null, isAuthenticated: false, error: null, pendingVerification: null });
  },

  /** Forgot password – send reset OTP */
  sendResetOtp: async ({ email }) => {
    set({ error: null });
    try {
      await forgotPassword({ email });
      return true;
    } catch (err) {
      const msg = extractError(err, "Failed to send reset code");
      set({ error: msg });
      throw err;
    }
  },

  /** Verify reset OTP (without consuming it) */
  verifyResetOtpCode: async ({ email, otp }) => {
    set({ error: null, isLoading: true });
    try {
      await verifyResetOtp({ email, otp });
      set({ isLoading: false });
      return true;
    } catch (err) {
      const msg = extractError(err, "Invalid code");
      set({ error: msg, isLoading: false });
      throw err;
    }
  },

  /** Reset password with OTP */
  resetPasswordWithOtp: async ({ email, otp, newPassword }) => {
    set({ error: null, isLoading: true });
    try {
      await resetPassword({ email, otp, newPassword });
      set({ isLoading: false });
      return true;
    } catch (err) {
      const msg = extractError(err, "Password reset failed");
      set({ error: msg, isLoading: false });
      throw err;
    }
  },

  /** Clear error */
  clearError: () => set({ error: null }),

  /** Update user data locally (after profile edit) */
  setUser: (user) => set({ user }),

  /** Clear pending verification (go back to login) */
  clearPendingVerification: () => set({ pendingVerification: null, error: null }),
}));

// Listen for forced logout (from axios interceptor) – skip API call to avoid loop
if (typeof window !== "undefined") {
  window.addEventListener("auth:logout", () => {
    useAuthStore.getState().logoutUser({ skipApi: true });
  });
}

export default useAuthStore;
