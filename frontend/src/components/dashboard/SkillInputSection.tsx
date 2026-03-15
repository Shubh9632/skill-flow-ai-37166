import { useState, KeyboardEvent } from "react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Search, X, Loader2 } from "lucide-react";
import { ResumeUploadModal } from "@/components/dashboard/ResumeUploadModal";

const SKILL_SUGGESTIONS = [
  "React", "TypeScript", "JavaScript", "Python", "Java", "C++",
  "Node.js", "Express", "MongoDB", "PostgreSQL", "MySQL",
  "HTML", "CSS", "Tailwind", "Bootstrap",
  "Git", "Docker", "Kubernetes", "AWS", "Azure",
  "Machine Learning", "Data Science", "AI", "PyTorch", "TensorFlow",
  "GraphQL", "REST API", "Redux", "Next.js", "Vue.js", "Angular"
];

interface SkillInputSectionProps {
  skills: string[];
  onSkillsChange: (skills: string[]) => void;
  onAnalyze: () => void;
  isAnalyzing: boolean;
  onSaveProfile?: () => void;
  onSkillsUpdated: (newSkills: string[]) => void;
}

export const SkillInputSection = ({
  skills,
  onSkillsChange,
  onAnalyze,
  isAnalyzing,
  onSaveProfile,
  onSkillsUpdated
}: SkillInputSectionProps) => {
  const [inputValue, setInputValue] = useState("");
  const [showSuggestions, setShowSuggestions] = useState(false);

  const filteredSuggestions = SKILL_SUGGESTIONS.filter(
    skill =>
      skill.toLowerCase().includes(inputValue.toLowerCase()) &&
      !skills.includes(skill) &&
      inputValue.length > 0
  );

  const handleAddSkill = (e?: React.FormEvent) => {
    e?.preventDefault();
    if (inputValue.trim()) {
      const newSkills = [...skills];
      if (!newSkills.includes(inputValue.trim())) {
        newSkills.push(inputValue.trim());
        onSkillsChange(newSkills);
      }
      setInputValue("");
      setShowSuggestions(false);
    }
  };

  const addSkill = (skill: string) => {
    if (skill.trim() && !skills.includes(skill.trim())) {
      onSkillsChange([...skills, skill.trim()]);
      setInputValue("");
      setShowSuggestions(false);
    }
  };

  const removeSkill = (skillToRemove: string) => {
    onSkillsChange(skills.filter((skill) => skill !== skillToRemove));
  };

  const handleClearAll = () => {
    onSkillsChange([]);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && inputValue.trim()) {
      handleAddSkill();
    }
  };

  return (
    <Card className="glass-card p-6 space-y-6">
      <div className="flex flex-wrap justify-between items-center gap-2">
        <h2 className="text-xl font-heading font-semibold">Your Skills</h2>
        <div className="flex gap-2">
          {skills.length > 0 && (
            <Button
              variant="ghost"
              size="sm"
              onClick={handleClearAll}
              className="text-muted-foreground hover:text-destructive"
            >
              Clear All
            </Button>
          )}
          {onSaveProfile && skills.length > 0 && (
            <Button
              variant="outline"
              size="sm"
              onClick={onSaveProfile}
            >
              Save Profile
            </Button>
          )}
        </div>
      </div>

      <div className="space-y-4">
        <div className="flex flex-wrap gap-2">
          <div className="relative flex-1">
            <Input
              placeholder="Type a skill and press Enter..."
              value={inputValue}
              onChange={(e) => {
                setInputValue(e.target.value);
                setShowSuggestions(e.target.value.length > 0);
              }}
              onKeyDown={handleKeyDown}
              onFocus={() => setShowSuggestions(inputValue.length > 0)}
              className="w-full"
            />

            {showSuggestions && filteredSuggestions.length > 0 && (
              <div className="absolute top-full left-0 right-0 mt-2 glass-card border border-primary/20 rounded-lg max-h-48 overflow-y-auto z-10">
                {filteredSuggestions.slice(0, 8).map((skill) => (
                  <button
                    key={skill}
                    onClick={() => addSkill(skill)}
                    className="w-full text-left px-4 py-2 hover:bg-primary/10 transition-colors"
                  >
                    {skill}
                  </button>
                ))}
              </div>
            )}
          </div>
          <ResumeUploadModal currentSkills={skills} onSkillsUpdated={onSkillsUpdated} />
        </div>

        <div className="flex flex-wrap gap-3 min-h-[60px]">
          {skills.map((skill) => (
            <Badge key={skill} className="skill-possessed gap-2 px-3 py-1.5">
              {skill}
              <X
                className="w-3 h-3 cursor-pointer hover:text-destructive"
                onClick={() => removeSkill(skill)}
              />
            </Badge>
          ))}
        </div>

        <p className="text-sm text-muted-foreground">
          {skills.length < 3
            ? `Enter at least ${3 - skills.length} more skill${3 - skills.length === 1 ? '' : 's'} to analyze your career potential.`
            : `${skills.length} skills added. Ready to analyze!`
          }
        </p>

        <Button
          variant="gradient"
          className="w-full flex items-center justify-center gap-2"
          size="lg"
          onClick={onAnalyze}
          disabled={skills.length < 3 || isAnalyzing}
        >
          {isAnalyzing && <Loader2 className="w-4 h-4 animate-spin" />}
          {isAnalyzing ? "Analyzing..." : "Analyze My Skills"}
        </Button>
      </div>
    </Card>
  );
};
