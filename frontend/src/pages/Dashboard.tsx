import { useState, useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { LogOut, User as UserIcon, Save, Sparkles, Loader2 } from "lucide-react";
import { useToast } from "@/hooks/use-toast";
import { SkillInputSection } from "@/components/dashboard/SkillInputSection";
import { RoleCard } from "@/components/dashboard/RoleCard";
import { SkillGapChart } from "@/components/dashboard/SkillGapChart";
import { JobsList } from "@/components/dashboard/JobsList";
import { AICareerInsight } from "@/components/dashboard/AICareerInsight";
import { ResumeUploadModal } from "@/components/dashboard/ResumeUploadModal";
import { CareerChat } from "@/components/dashboard/CareerChat";
import { api, AnalysisResult, UIRoleMatch, UserProfile } from "@/services/api";
import { Logo } from "@/components/Logo";
import { useNavigate } from "react-router-dom";
import { useAuth, useUser } from "@clerk/clerk-react";

const Dashboard = () => {
  const { toast } = useToast();
  const navigate = useNavigate();
  const { signOut, isLoaded: authLoaded, getToken } = useAuth();
  const { user, isLoaded: userLoaded } = useUser();
  const [skills, setSkills] = useState<string[]>([]);
  const [isAnalyzed, setIsAnalyzed] = useState(false);
  const [analysisResults, setAnalysisResults] = useState<AnalysisResult | null>(null);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [loading, setLoading] = useState(true);
  const [userProfile, setUserProfile] = useState<UserProfile | null>(null);
  const [userEmail, setUserEmail] = useState("");
  const [activeTab, setActiveTab] = useState("overview");

  const handleSaveProfile = async () => {
    try {
      const token = await getToken();
      await api.updateSkills(skills, token);
      // Refresh user profile to update header if needed
      const data = await api.getMe(token);
      if (data.profile) setUserProfile(data.profile);

      toast({
        title: "Success",
        description: "Skills saved to profile.",
      });
    } catch (error) {
      console.error("Failed to save skills", error);
      toast({
        title: "Error",
        description: "Failed to save skills.",
        variant: "destructive"
      });
    }
  };

  // Load saved profile from API or Clerk user data
  useEffect(() => {
    // Safety timeout to prevent infinite loading screen
    const timeoutId = setTimeout(() => {
      if (loading) {
        console.warn("Dashboard: Loading timed out after 20s. Forcing loading to false.");
        setLoading(false);
      }
    }, 20000);

    const loadProfile = async () => {
      console.log("Dashboard: Auth state check", { authLoaded, userLoaded, isSignedIn: !!user });
      
      // If auth is loaded but not signed in, we shouldn't be here (ProtectedRoute handles this),
      // but let's be safe.
      if (authLoaded && !userLoaded && !user) {
         console.log("Dashboard: Waiting for user object...");
         // We don't return here yet, we want to see if getToken works anyway
      }

      try {
        if (!authLoaded) return;

        // Set email from Clerk user
        if (user?.primaryEmailAddress?.emailAddress) {
          setUserEmail(user.primaryEmailAddress.emailAddress);
        }

        console.log("Dashboard: Requesting token...");
        const token = await getToken().catch(err => {
          console.error("Dashboard: getToken failed", err);
          return null;
        });
        
        if (!token) {
          console.warn("Dashboard: No token retrieved. Checking localStorage fallback.");
        }

        console.log("Dashboard: Fetching profile from /api/v1/auth/me...");
        const data = await api.getMe(token).catch((err) => {
          console.error("Dashboard: /me API fetch failed", err);
          return null;
        });
        
        if (data) {
          console.log("Dashboard: Profile data received", { hasSkills: !!data.skills });
          if (data.skills) setSkills(data.skills);
          if (data.email) setUserEmail(data.email);
          if (data.profile) setUserProfile(data.profile);
        } else {
          console.log("Dashboard: No API data, checking localStorage fallback");
          const savedSkills = localStorage.getItem("userSkills");
          if (savedSkills) {
            setSkills(JSON.parse(savedSkills));
          }
        }
      } catch (error) {
        console.error("Dashboard: Critical loadProfile error", error);
      } finally {
        console.log("Dashboard: Finalizing load");
        setLoading(false);
        clearTimeout(timeoutId);
      }
    };

    if (authLoaded) {
      loadProfile();
    }

    return () => clearTimeout(timeoutId);
  }, [authLoaded, userLoaded, user]);

  const performAnalysis = async (currentSkills: string[]) => {
    if (currentSkills.length < 3) {
      setIsAnalyzed(false);
      setAnalysisResults(null);
      return;
    }

    setIsAnalyzing(true);
    try {
      const token = await getToken();
      const results = await api.analyzeSkills(currentSkills, token);
      setAnalysisResults(results);
      setIsAnalyzed(true);
      setActiveTab("analysis");

      toast({
        title: "Analysis Complete",
        description: "We've found some great roles for you!",
      });
    } catch (error) {
      console.error("Analysis failed:", error);
      toast({
        title: "Analysis Failed",
        description: "Could not analyze skills. Please try again.",
        variant: "destructive",
      });
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleAnalyze = async () => {
    await performAnalysis(skills);
  };

  const handleSkillsUpdated = (newSkills: string[]) => {
    setSkills(newSkills);
    // Optionally trigger analysis or save
  };

  const handleLogout = async () => {
    try {
      await signOut();
      localStorage.removeItem("token");
      localStorage.removeItem("userSkills");
      navigate("/");
    } catch (error) {
      console.error("Logout failed:", error);
      toast({
        title: "Error",
        description: "Failed to logout. Please try again.",
        variant: "destructive",
      });
    }
  };

  // Derived state for greeting
  const userName = userProfile?.full_name || user?.fullName || user?.firstName || userEmail.split("@")[0] || "User";

  if (!authLoaded || !userLoaded || loading) {
    console.log("Dashboard: Showing spinner", { authLoaded, userLoaded, loading });
    return (
      <div className="flex flex-col items-center justify-center min-h-screen gap-4">
        <Loader2 className="w-8 h-8 animate-spin text-primary" />
        <p className="text-muted-foreground animate-pulse text-sm">Loading your career dashboard...</p>
        
        {/* Fallback for users stuck on loading */}
        <div className="mt-8 flex flex-col items-center gap-2">
            <Button 
                variant="outline" 
                size="sm" 
                onClick={() => window.location.reload()}
                className="text-xs opacity-50 hover:opacity-100 transition-opacity"
            >
                Stuck? Refresh Page
            </Button>
            <p className="text-[10px] text-muted-foreground max-w-[200px] text-center">
                Checking connection to Clerk and AI services...
            </p>
        </div>
      </div>
    );
  }

  console.log("Dashboard: Rendering content");

  return (
    <div className="min-h-screen ai-background">
      {/* Header */}
      <header className="border-b border-border/40 bg-background/80 backdrop-blur-md sticky top-0 z-50">
        <div className="container mx-auto px-4 h-16 flex items-center justify-between">
          <Logo size="sm" linkTo="/" />

          <div className="flex items-center gap-4">
            <span className="font-heading text-lg font-bold hidden md:inline-block transition-all duration-500 hover:scale-[1.02] hover:invert hover:drop-shadow-[0_0_15px_rgba(var(--primary),0.6)] cursor-default">
              Hi, <span className="text-primary">{userName}</span>
            </span>
            <Button variant="ghost" size="icon" onClick={() => navigate("/profile")}>
              <UserIcon className="w-5 h-5" />
            </Button>
            <Button variant="ghost" size="icon" onClick={handleLogout}>
              <LogOut className="w-5 h-5" />
            </Button>
          </div>
        </div>
      </header>

      <div className="w-full max-w-screen-xl mx-auto px-4 py-6 sm:py-8">
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 sm:gap-8">
          {/* Left Column - Skills Input & Analysis */}
          <div className="lg:col-span-2 space-y-6">
            {/* Skill Input */}
            <SkillInputSection
              skills={skills}
              onSkillsChange={setSkills}
              onAnalyze={handleAnalyze}
              isAnalyzing={isAnalyzing}
              onSkillsUpdated={handleSkillsUpdated}
              onSaveProfile={handleSaveProfile}
            />

            {/* Analysis Results */}
            {isAnalyzed && analysisResults && (
              <>
                {/* AI Insight Box */}
                <AICareerInsight skills={skills} />

                {/* Role Compatibility Cards */}
                <div>
                  <div className="flex items-center justify-between mb-4">
                    <h2 className="font-heading text-2xl">Top Matching Roles</h2>
                    <Button 
                      variant="ghost" 
                      size="sm" 
                      onClick={() => window.open(`${import.meta.env.VITE_API_BASE_URL}/api/v1/debug/status`, '_blank')}
                      className="text-xs text-muted-foreground hover:text-primary transition-colors h-7 gap-1"
                    >
                      <Loader2 className="w-3 h-3" />
                      System Status
                    </Button>
                  </div>
                  <div className="grid md:grid-cols-2 gap-4">
                    {analysisResults.roleMatches.map((role: UIRoleMatch) => (
                      <RoleCard
                        key={role.role}
                        role={role.role}
                        compatibility={role.compatibility}
                        matchedSkills={role.matchedSkills || []}
                        missingSkills={role.missingSkills || []}
                        description={role.description || `Role match for ${role.role}`}
                      />
                    ))}
                  </div>
                </div>

                {/* Skill Gap Analysis - Only show if data available */}
                {analysisResults.skillCategories && analysisResults.skillCategories.length > 0 && (
                  <SkillGapChart
                    categories={analysisResults.skillCategories}
                    recommendedSkills={analysisResults.recommendedSkills}
                    readinessPercentage={analysisResults.readinessPercentage}
                  />
                )}

                {/* AI Career Chat */}
                <CareerChat />
              </>
            )}

            {/* Placeholder when not analyzed */}
            {!isAnalyzed && (
              <Card className="glass-card p-12 text-center">
                <Sparkles className="w-16 h-16 text-primary mx-auto mb-4 opacity-50" />
                <h3 className="font-heading text-xl mb-2 text-muted-foreground">
                  Ready to discover your career path?
                </h3>
                <p className="text-muted-foreground">
                  Add your skills above and click "Analyze My Skills" to get personalized role recommendations.
                </p>
              </Card>
            )}
          </div>

          {/* Right Column - Job Opportunities */}
          <div className="space-y-6">
            <JobsList
              skills={skills}
              role={analysisResults?.bestRole}
              preferences={userProfile?.preferences}
              userCountry={userProfile?.country}
            />
          </div>
        </div>
      </div>
    </div>
  );
};

export default Dashboard;
