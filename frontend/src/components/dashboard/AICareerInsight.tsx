import { useState, useEffect, useRef } from "react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { RefreshCw, Sparkles, ExternalLink, Loader2 } from "lucide-react";
import { api, InsightResponse, getErrorMessage } from "@/services/api";
import { useToast } from "@/hooks/use-toast";
import { Progress } from "@/components/ui/progress";
import { useAuth } from "@clerk/clerk-react";

interface AICareerInsightProps {
    skills: string[];
}

export const AICareerInsight = ({ skills }: AICareerInsightProps) => {
    const { toast } = useToast();
    const [insight, setInsight] = useState<InsightResponse | null>(null);
    const [loading, setLoading] = useState(false);
    // Guard against concurrent calls (e.g. useEffect + manual refresh button)
    const isFetchingRef = useRef(false);

    const { getToken } = useAuth();

    const fetchInsight = async () => {
        if (!skills || skills.length === 0) return;
        if (isFetchingRef.current) return; // Prevent double-submission

        isFetchingRef.current = true;
        setLoading(true);
        try {
            const token = await getToken();
            const data = await api.getInsights(skills, token);
            setInsight(data);
        } catch (error: unknown) {
            console.error("Failed to fetch insights", error);
            toast({
                title: "Insight Generation Failed",
                description: getErrorMessage(error),
                variant: "destructive",
            });
        } finally {
            setLoading(false);
            isFetchingRef.current = false;
        }
    };

    useEffect(() => {
        fetchInsight();
    }, [skills]);

    if (loading && !insight) {
        return (
            <Card className="glass-card p-6 border-primary/20 relative overflow-hidden">
                <div className="absolute inset-0 bg-gradient-to-r from-primary/5 via-transparent to-transparent animate-pulse" />
                <div className="flex items-center gap-3 mb-4">
                    <Sparkles className="w-5 h-5 text-primary animate-pulse" />
                    <h3 className="font-heading text-lg text-primary">AI Career Insight</h3>
                </div>
                <div className="space-y-3">
                    <div className="h-4 bg-primary/10 rounded w-3/4 animate-pulse" />
                    <div className="h-4 bg-primary/10 rounded w-1/2 animate-pulse" />
                </div>
            </Card>
        );
    }

    if (!insight) return null;

    return (
        <Card className="glass-card p-6 border-primary/20 relative overflow-hidden group hover:border-primary/40 transition-colors">
            <div className="absolute top-0 right-0 p-4 opacity-0 group-hover:opacity-100 transition-opacity">
                <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 text-muted-foreground hover:text-primary"
                    onClick={fetchInsight}
                    disabled={loading}
                    title="Refresh AI insights"
                >
                    {loading ? (
                        <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                        <RefreshCw className="w-4 h-4" />
                    )}
                </Button>
            </div>

            <div className="flex items-start gap-4">
                <div className="p-3 rounded-xl bg-primary/10 text-primary">
                    <Sparkles className="w-6 h-6" />
                </div>

                <div className="flex-1 space-y-4">
                    <div>
                        <h3 className="font-heading text-lg text-foreground mb-1">AI Career Insight</h3>
                        <p className="text-muted-foreground leading-relaxed">
                            {insight.one_line}
                        </p>
                    </div>

                    {/* Score Bar */}
                    <div className="space-y-2">
                        <div className="flex justify-between text-sm">
                            <span className="text-muted-foreground">Current Match</span>
                            <span className="font-medium text-primary">{insight.data.current_score}%</span>
                        </div>
                        <Progress value={insight.data.current_score} className="h-2" />
                        <div className="flex justify-between text-xs text-muted-foreground">
                            <span>Target: {insight.data.target_score}%</span>
                        </div>
                    </div>

                    {/* Next Steps */}
                    {insight.data.next_steps.length > 0 && (
                        <div className="pt-2 border-t border-border/50">
                            <h4 className="text-sm font-medium mb-3">Recommended Next Step</h4>
                            <div className="space-y-3">
                                {insight.data.next_steps.slice(0, 2).map((step, index) => (
                                    <div key={index} className="bg-background/50 p-3 rounded-lg border border-border/50">
                                        <div className="flex justify-between items-start mb-1">
                                            <span className="font-medium text-sm text-primary">{step.skill}</span>
                                            {step.resource.url && (
                                                <a
                                                    href={step.resource.url}
                                                    target="_blank"
                                                    rel="noopener noreferrer"
                                                    className="text-xs flex items-center gap-1 text-muted-foreground hover:text-primary transition-colors"
                                                >
                                                    Resource <ExternalLink className="w-3 h-3" />
                                                </a>
                                            )}
                                        </div>
                                        <p className="text-xs text-muted-foreground mb-2">{step.why}</p>
                                    </div>
                                ))}
                            </div>
                        </div>
                    )}
                </div>
            </div>
        </Card>
    );
};
