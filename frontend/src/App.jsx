import { BrowserRouter, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { useState } from "react";
import LoginPage from "./pages/Login/LoginPage";
import SignUpPage from "./pages/SignupPage/SignupPage";
import HomePage from "./pages/HomePage/HomePage";
import ForgotPasswordPage from "./pages/ForgotPassword/ForgotPassword";
import SearchPage from "./pages/Search/SearchPage";
import StockDetailPage from "./pages/StockDetail/StockDetailPage";
import AppLayout from "./components/Applayout";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import RequireAuth from "./auth/RequireAuth";
import { signUp, logIn, logOut, resetPassword } from "./auth/authService";
import WatchlistPage from "./pages/WatchList/WatchListPage";
import NewsPage from "./pages/News/NewsPage";
import WhyMovedPage from "./pages/WhyMoved/WhyMovedPage";
import SourcesPage from "./pages/WhyMoved/SourcesPage";
import ChatPage from "./pages/Chat/ChatPage";
import ChatSourcesPage from "./pages/ChatSources/ChatSourcesPage";
import ProfilePage from "./pages/Profile/ProfilePage";


function LoginRoute() {
  const navigate = useNavigate();
  const { user, loading } = useAuth();
  if (loading) return null;
  if (user) return <Navigate to="/home" replace />; // already logged in

  return (
    <LoginPage
      onLogin={async (credentials) => {
        await logIn(credentials); // throws "Invalid email or password" on failure
        navigate("/home");
      }}
      onForgotPassword={() => navigate("/forgot-password")}
      onCreateAccount={() => navigate("/signup")}
    />
  );
}

function SignUpRoute() {
  const navigate = useNavigate();
  return (
    <SignUpPage
      onSignUp={async (data) => {
        await signUp(data); // throws on failure, so navigate below is skipped
        navigate("/home");
      }}
      onBack={() => navigate("/")}
    />
  );
}

function ForgotPasswordRoute() {
  const navigate = useNavigate();
  return (
    <ForgotPasswordPage
      onSendLink={(email) => resetPassword(email)} // page shows the confirmation itself
      onBack={() => navigate("/")}
      onLogin={() => navigate("/")}
    />
  );
}

function ProfileRoute() {
  const navigate = useNavigate();
  const [logoutOpen, setLogoutOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);

  const confirmLogout = async () => {
    setLoggingOut(true);
    try {
      await logOut();
      navigate("/");
    } finally {
      setLoggingOut(false);
      setLogoutOpen(false);
    }
  };

  return (
    <ProfilePage
      onLogOut={async () => {
        await logOut(); // clears the Firebase session token
        // replace: the signed-in screens are dropped from history, so Back cannot return to them
        navigate("/", { replace: true });
      }}
    />
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          {/* Logged-out screens (no bottom nav) */}
          <Route path="/" element={<LoginRoute />} />
          <Route path="/signup" element={<SignUpRoute />} />
          <Route path="/forgot-password" element={<ForgotPasswordRoute />} />

          {/* Logged-in screens: must be signed in, and all get the bottom nav */}
          <Route
            element={
              <RequireAuth>
                <AppLayout />
              </RequireAuth>
            }
          >
            <Route path="/home" element={<HomePage />} />
            <Route path="/search" element={<SearchPage />} />
            <Route path="/stock/:symbol" element={<StockDetailPage />} />
            <Route path="/watchlist" element={<WatchlistPage />} />
            <Route path="/stock/:symbol/news" element={<NewsPage />} />
            <Route path="/stock/:symbol/why" element={<WhyMovedPage />} />
            <Route path="/stock/:symbol/why/sources" element={<SourcesPage />} />
            <Route path="/profile" element={<ProfileRoute />} />
          </Route>
          {/* Logged-in, full-screen chat (no bottom nav, so the message box sits at the bottom) */}
          <Route
            path="/stock/:symbol/chat"
            element={
              <RequireAuth>
                <ChatPage />
              </RequireAuth>
            }
          />
          <Route
            path="/chat"
            element={
              <RequireAuth>
                <ChatPage />
              </RequireAuth>
            }
          />
          <Route
            path="/chat/sources"
            element={
              <RequireAuth>
                <ChatSourcesPage />
              </RequireAuth>
            }
          />

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}