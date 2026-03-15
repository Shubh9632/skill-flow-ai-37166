import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Target } from "lucide-react";

interface RoleCardProps {
  role: string;
  compatibility: number;
  matchedSkills: string[];
  missingSkills: string[];
  description: string;
}

export const RoleCard = ({
  role,
  compatibility,
  matchedSkills,
  missingSkills,
  description
}: RoleCardProps) => {
  const getCompatibilityColor = (score: number) => {
    if (score >= 80) return "text-secondary";
    if (score >= 60) return "text-primary";
    return "text-warning";
  };

  return (
    <Card className="glass-card p-6 hover-lift">
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="font-heading text-xl">{role}</h3>
          <div className={`text-3xl font-bold ${getCompatibilityColor(compatibility)}`}>
            {compatibility}%
          </div>
        </div>

        <div className="relative w-full h-3 bg-muted/20 rounded-full overflow-hidden">
          <div
            className={`h-full rounded-full transition-all duration-1000 ${compatibility >= 80 ? 'bg-secondary' :
                compatibility >= 60 ? 'bg-primary' :
                  'bg-warning'
              }`}
            style={{ width: `${compatibility}%` }}
          />
        </div>

        <div className="space-y-2">
          <div>
            <p className="text-xs text-muted-foreground mb-1.5">Matching Skills</p>
            <div className="flex flex-wrap gap-2">
              {matchedSkills.map((skill) => (
                <Badge key={skill} className="skill-possessed text-xs">
                  {skill}
                </Badge>
              ))}
            </div>
          </div>

          {missingSkills.length > 0 && (
            <div>
              <p className="text-xs text-muted-foreground mb-1.5">Skills to Learn</p>
              <div className="flex flex-wrap gap-2">
                {missingSkills.map((skill) => (
                  <Badge key={skill} className="skill-missing text-xs">
                    {skill}
                  </Badge>
                ))}
              </div>
            </div>
          )}
        </div>

        <Dialog>
          <DialogTrigger asChild>
            <Button variant="outline" className="w-full">
              View Details
            </Button>
          </DialogTrigger>
          <DialogContent className="glass-card border-primary/20">
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2">
                <Target className="w-5 h-5 text-primary" />
                {role} - Detailed Breakdown
              </DialogTitle>
            </DialogHeader>
            <div className="space-y-4 pt-4">
              <div>
                <p className="text-muted-foreground mb-4">{description}</p>
              </div>

              <div>
                <h4 className="font-semibold mb-2">Compatibility: {compatibility}%</h4>
                <p className="text-sm text-muted-foreground">
                  You have {matchedSkills.length} out of {matchedSkills.length + missingSkills.length} required skills.
                </p>
              </div>

              <div>
                <h4 className="font-semibold mb-2 text-secondary">Your Strengths</h4>
                <div className="flex flex-wrap gap-2">
                  {matchedSkills.map((skill) => (
                    <Badge key={skill} className="skill-possessed">
                      {skill}
                    </Badge>
                  ))}
                </div>
              </div>

              {missingSkills.length > 0 && (
                <div>
                  <h4 className="font-semibold mb-2 text-warning">Focus Areas</h4>
                  <div className="flex flex-wrap gap-2">
                    {missingSkills.map((skill) => (
                      <Badge key={skill} className="skill-missing">
                        {skill}
                      </Badge>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </DialogContent>
        </Dialog>
      </div>
    </Card>
  );
};
