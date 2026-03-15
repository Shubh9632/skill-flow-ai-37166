import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { TrendingUp } from "lucide-react";

interface SkillCategory {
  name: string;
  current: number;
  required: number;
}

interface SkillGapChartProps {
  categories: SkillCategory[];
  recommendedSkills: string[];
  readinessPercentage: number;
}

export const SkillGapChart = ({ 
  categories, 
  recommendedSkills,
  readinessPercentage 
}: SkillGapChartProps) => {
  const getBarColor = (percentage: number) => {
    if (percentage >= 80) return "bg-secondary";
    if (percentage >= 50) return "bg-primary";
    return "bg-warning";
  };

  return (
    <Card className="glass-card p-6">
      <h2 className="font-heading text-xl mb-6 flex items-center gap-2">
        <TrendingUp className="w-5 h-5 text-warning" />
        Skill Gap Analysis
      </h2>
      
      <div className="space-y-6">
        {/* Readiness Indicator */}
        <div className="text-center p-6 glass-card rounded-xl border border-primary/20">
          <div className="text-5xl font-heading font-bold text-primary mb-2">
            {readinessPercentage}%
          </div>
          <p className="text-muted-foreground">
            Ready for your desired role
          </p>
        </div>

        {/* Category Bars */}
        <div className="space-y-4">
          {categories.map((category) => {
            const percentage = Math.round((category.current / category.required) * 100);
            return (
              <div key={category.name}>
                <div className="flex justify-between mb-2">
                  <span className="text-sm font-medium">{category.name}</span>
                  <span className={`text-sm font-semibold ${
                    percentage >= 80 ? 'text-secondary' :
                    percentage >= 50 ? 'text-primary' :
                    'text-warning'
                  }`}>
                    {percentage}%
                  </span>
                </div>
                <div className="w-full bg-muted/20 rounded-full h-3 overflow-hidden">
                  <div 
                    className={`h-3 rounded-full transition-all duration-1000 ${getBarColor(percentage)}`}
                    style={{ width: `${percentage}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
        
        {/* Recommended Skills */}
        <div className="pt-4 border-t border-border/50">
          <h4 className="font-medium mb-3">Recommended Skills to Learn:</h4>
          <div className="flex flex-wrap gap-2">
            {recommendedSkills.map((skill) => (
              <Badge key={skill} className="skill-required">
                {skill}
              </Badge>
            ))}
          </div>
          <div className="mt-4 space-y-2">
            {recommendedSkills.slice(0, 3).map((skill) => (
              <a 
                key={skill}
                href="#"
                className="block text-sm text-primary hover:text-primary-glow transition-colors"
              >
                → Learn more about {skill}
              </a>
            ))}
          </div>
        </div>
      </div>
    </Card>
  );
};
