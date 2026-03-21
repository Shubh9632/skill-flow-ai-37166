import { Toaster } from "@/components/ui/toaster";
import { Toaster as Sonner } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Routes, Route } from "react-router-dom";
import { AuthenticateWithRedirectCallback } from "@clerk/clerk-react";
import Index from "./pages/Index";
import Auth from "./pages/Auth";
import Dashboard from "./pages/Dashboard";
import Profile from "./pages/Profile";
import NotFound from "./pages/NotFound";
import ProtectedRoute from "./components/ProtectedRoute";
import { ApiDebugPanel } from "@/components/dashboard/ApiDebugPanel";

const queryClient = new QueryClient();

const App = () => (
    <QueryClientProvider client={queryClient}>
        <TooltipProvider>
            <Toaster />
            <Sonner />
            <BrowserRouter>
                <Routes>
                    {/* Public routes */}
                    <Route path="/" element={<Index />} />
                    <Route path="/auth" element={<Auth />} />
                    <Route path="/signup" element={<Auth />} />

                    {/* Protected routes */}
                    <Route path="/dashboard" element={
                        <ProtectedRoute>
                            <Dashboard />
                        </ProtectedRoute>
                    } />
                    <Route path="/profile" element={
                        <ProtectedRoute>
                            <Profile />
                        </ProtectedRoute>
                    } />

                    {/*
                        Clerk OAuth SSO callback.
                        Must be before the wildcard "*" route.
                        Clerk redirects here after Google/GitHub/etc sign-in.
                        Set Allowed Redirect URL in Clerk Dashboard to:
                          http://localhost:3001/sso-callback  (dev)
                          https://yourdomain.com/sso-callback (prod)
                    */}
                    <Route
                        path="/sso-callback"
                        element={
                            <AuthenticateWithRedirectCallback
                                afterSignInUrl="/dashboard"
                                afterSignUpUrl="/dashboard"
                            />
                        }
                    />

                    {/* Catch-all — MUST be last */}
                    <Route path="*" element={<NotFound />} />
                </Routes>
            </BrowserRouter>
            {import.meta.env.DEV && <ApiDebugPanel />}
        </TooltipProvider>
    </QueryClientProvider>
);

export default App;
