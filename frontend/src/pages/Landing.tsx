import { Button } from "@/components/ui/button";
import { ArrowRight, Sparkles, Target, TrendingUp } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import heroBackground from "@/assets/hero-background.jpg";
import { Logo } from "@/components/Logo";
import { useAuth } from "@clerk/clerk-react";
import { useEffect } from "react";

const Landing = () => {
  const { isSignedIn, isLoaded } = useAuth();
  const navigate = useNavigate();

  // Redirect to dashboard if already signed in
  useEffect(() => {
    if (isLoaded && isSignedIn) {
      navigate("/dashboard", { replace: true });
    }
  }, [isLoaded, isSignedIn, navigate]);
  return (
    <div className="min-h-screen bg-gradient-hero">
      {/* Hero Section */}
      <section className="relative ai-background min-h-screen flex items-center justify-center overflow-hidden">
        <div
          className="absolute inset-0 opacity-30"
          style={{
            backgroundImage: `url(${heroBackground})`,
            backgroundSize: 'cover',
            backgroundPosition: 'center',
          }}
        />

        <div className="container relative z-10 mx-auto px-4 py-20">
          <div className="text-center max-w-4xl mx-auto space-y-8">
            {/* Logo/Brand */}
            <div className="flex justify-center">
              <Logo size="xl" />
            </div>

            {/* Tagline */}
            <div className="flex items-center justify-center gap-3 text-2xl md:text-3xl font-heading text-muted-foreground">
              <span className="text-secondary">Skill</span>
              <ArrowRight className="w-6 h-6" />
              <span className="text-primary">Role</span>
              <ArrowRight className="w-6 h-6" />
              <span className="text-warning">Job</span>
            </div>

            {/* Value Proposition */}
            <p className="text-xl md:text-2xl text-foreground/90 max-w-3xl mx-auto leading-relaxed">
              Analyze your skills, bridge the gap, and find real-time opportunities with intelligent AI-powered career mapping.
            </p>

            {/* CTA Buttons */}
            <div className="flex flex-col sm:flex-row gap-4 justify-center items-center pt-4">
              <Button asChild variant="hero" size="xl">
                <Link to="/auth">
                  Get Started — Free
                  <ArrowRight className="w-5 h-5" />
                </Link>
              </Button>
              <Button asChild variant="outline" size="xl">
                <Link to="/auth">
                  See Demo
                </Link>
              </Button>
            </div>

            {/* Trust Badge */}
            <p className="text-sm text-muted-foreground pt-4">
              🔒 Your data is secure and encrypted
            </p>
          </div>
        </div>
      </section>

      {/* Features Section */}
      <section className="py-24 relative">
        <div className="container mx-auto px-4">
          <div className="text-center mb-16">
            <h2 className="font-heading text-4xl md:text-5xl mb-4">
              Intelligent Career <span className="text-primary">Mapping</span>
            </h2>
            <p className="text-xl text-muted-foreground max-w-2xl mx-auto">
              Three powerful tools to accelerate your career journey
            </p>
          </div>

          <div className="grid md:grid-cols-3 gap-8 max-w-6xl mx-auto">
            {/* Feature 1 */}
            <div className="glass-card p-8 hover-lift rounded-2xl">
              <div className="w-14 h-14 rounded-xl bg-primary/20 flex items-center justify-center mb-6">
                <Target className="w-7 h-7 text-primary" />
              </div>
              <h3 className="font-heading text-2xl mb-4">AI Role Recommendation</h3>
              <p className="text-muted-foreground leading-relaxed">
                Match your unique skill set to the perfect career roles with precision AI analysis and compatibility scoring.
              </p>
            </div>

            {/* Feature 2 */}
            <div className="glass-card p-8 hover-lift rounded-2xl">
              <div className="w-14 h-14 rounded-xl bg-warning/20 flex items-center justify-center mb-6">
                <TrendingUp className="w-7 h-7 text-warning" />
              </div>
              <h3 className="font-heading text-2xl mb-4">Skill Gap Analyzer</h3>
              <p className="text-muted-foreground leading-relaxed">
                Visualize exactly what skills you need to learn to reach your target role with actionable learning paths.
              </p>
            </div>

            {/* Feature 3 */}
            <div className="glass-card p-8 hover-lift rounded-2xl">
              <div className="w-14 h-14 rounded-xl bg-secondary/20 flex items-center justify-center mb-6">
                <Sparkles className="w-7 h-7 text-secondary" />
              </div>
              <h3 className="font-heading text-2xl mb-4">Real-Time Job Feed</h3>
              <p className="text-muted-foreground leading-relaxed">
                Discover live opportunities from top platforms with instant skill-match analysis for each position.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* CTA Section */}
      <section className="py-24 relative">
        <div className="container mx-auto px-4">
          <div className="glass-card rounded-3xl p-12 md:p-16 text-center max-w-4xl mx-auto">
            <h2 className="font-heading text-4xl md:text-5xl mb-6">
              Ready to Transform Your Career?
            </h2>
            <p className="text-xl text-muted-foreground mb-8 max-w-2xl mx-auto">
              Join thousands of students mapping their skills to dream jobs
            </p>
            <Button asChild variant="hero" size="xl">
              <Link to="/auth">
                Start Your Journey
                <ArrowRight className="w-5 h-5" />
              </Link>
            </Button>
          </div>
        </div>
      </section>
    </div>
  );
};

export default Landing;
