import { SignIn, SignUp } from "@clerk/clerk-react";
import { Link, useLocation } from "react-router-dom";
import { Logo } from "@/components/Logo";

const Auth = () => {
  const location = useLocation();
  const isSignUp = location.pathname === "/signup";

  return (
    <div className="min-h-screen ai-background flex flex-col items-center justify-center p-4 gap-6">
      {/* Brand */}
      <div className="text-center">
        <div className="flex justify-center mb-2">
          <Logo size="lg" linkTo="/" />
        </div>
        <p className="text-muted-foreground text-sm">Skill → Role → Job</p>
      </div>

      {/* Clerk UI */}
      <div className="w-full flex justify-center">
        {isSignUp ? (
          <SignUp
            signInUrl="/auth"
            afterSignUpUrl="/dashboard"
            afterSignInUrl="/dashboard"
          />
        ) : (
          <SignIn
            signUpUrl="/signup"
            afterSignInUrl="/dashboard"
            afterSignUpUrl="/dashboard"
            fallbackRedirectUrl="/dashboard"
          />
        )}
      </div>

      {/* Back to Home */}
      <Link to="/" className="text-sm text-muted-foreground hover:text-primary transition-colors">
        ← Back to Home
      </Link>
    </div>
  );
};

export default Auth;
