import { useState, useRef } from "react";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger, DialogFooter } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Upload, FileText, Check, X, Loader2, Plus } from "lucide-react";
import { useAuth } from "@clerk/clerk-react";
import { api, getErrorMessage } from "@/services/api";
import { useToast } from "@/hooks/use-toast";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";

interface ResumeUploadModalProps {
    currentSkills: string[];
    onSkillsUpdated: (newSkills: string[]) => void;
}

export const ResumeUploadModal = ({ currentSkills, onSkillsUpdated }: ResumeUploadModalProps) => {
    const { toast } = useToast();
    const { getToken } = useAuth();
    const [isOpen, setIsOpen] = useState(false);
    const [file, setFile] = useState<File | null>(null);
    const [loading, setLoading] = useState(false);
    const [extractedSkills, setExtractedSkills] = useState<string[]>([]);
    const [selectedSkills, setSelectedSkills] = useState<Set<string>>(new Set());
    const [step, setStep] = useState<"upload" | "review">("upload");
    const [manualSkill, setManualSkill] = useState("");
    const fileInputRef = useRef<HTMLInputElement>(null);

    const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
        // Prevent re-triggering while a request is in flight
        if (loading) return;

        if (e.target.files && e.target.files[0]) {
            const selectedFile = e.target.files[0];

            // Client-side validation
            if (selectedFile.type !== "application/pdf") {
                toast({
                    title: "Invalid file type",
                    description: "Please upload a PDF file.",
                    variant: "destructive",
                });
                return;
            }

            if (selectedFile.size > 5 * 1024 * 1024) {
                toast({
                    title: "File too large",
                    description: "Max file size is 5MB.",
                    variant: "destructive",
                });
                return;
            }

            setFile(selectedFile);
            handleUpload(selectedFile);
        }
    };

    const handleUpload = async (fileToUpload: File) => {
        if (loading) return; // Prevent duplicate submissions
        setLoading(true);
        try {
            const token = await getToken();
            const response = await api.extractSkillsFromResume(fileToUpload, token);
            setExtractedSkills(response.extracted);

            // Pre-select skills that are NOT already in currentSkills
            const newSkills = response.extracted.filter(s => !currentSkills.includes(s));
            setSelectedSkills(new Set(newSkills));

            setStep("review");
            toast({
                title: "Skills Extracted",
                description: `Found ${response.extracted.length} skills.`,
            });
        } catch (error: unknown) {
            console.error("Extraction error:", error);
            toast({
                title: "Extraction Failed",
                description: getErrorMessage(error),
                variant: "destructive",
            });
            setFile(null); // Reset to allow retry
        } finally {
            setLoading(false);
        }
    };

    const toggleSkill = (skill: string) => {
        const newSelected = new Set(selectedSkills);
        if (newSelected.has(skill)) {
            newSelected.delete(skill);
        } else {
            newSelected.add(skill);
        }
        setSelectedSkills(newSelected);
    };

    const handleAddManualSkill = () => {
        if (!manualSkill.trim()) return;
        const skill = manualSkill.trim().toLowerCase();

        if (!extractedSkills.includes(skill)) {
            setExtractedSkills(prev => [...prev, skill]);
        }

        const newSelected = new Set(selectedSkills);
        newSelected.add(skill);
        setSelectedSkills(newSelected);
        setManualSkill("");
    };

    const handleSelectAll = () => {
        const allNew = extractedSkills.filter(s => !currentSkills.includes(s));
        setSelectedSkills(new Set(allNew));
    };

    const handleDeselectAll = () => {
        setSelectedSkills(new Set());
    };

    const handleConfirm = async () => {
        if (loading) return; // Prevent duplicate submissions
        setLoading(true);
        try {
            // Merge skills
            const skillsToAdd = Array.from(selectedSkills);
            const mergedSkills = Array.from(new Set([...currentSkills, ...skillsToAdd])).slice(0, 50); // Cap at 50

            // Fetch token for authenticated API calls
            const token = await getToken();

            // 1. Update Skills
            await api.updateSkills(mergedSkills, token);
            toast({ title: "Skills Updated", description: "Your profile has been updated." });

            // 2. Analyze
            await api.analyzeSkills(mergedSkills, token);
            toast({ title: "Analysis Refreshed", description: "Career path re-calculated." });

            onSkillsUpdated(mergedSkills);
            setIsOpen(false);

            // Reset state
            setFile(null);
            setStep("upload");
            setExtractedSkills([]);
            setSelectedSkills(new Set());

        } catch (error: unknown) {
            console.error("Update error:", error);
            toast({
                title: "Update Failed",
                description: getErrorMessage(error),
                variant: "destructive",
            });
        } finally {
            setLoading(false);
        }
    };

    return (
        <Dialog open={isOpen} onOpenChange={setIsOpen}>
            <DialogTrigger asChild>
                <Button variant="outline" className="gap-2">
                    <Upload className="w-4 h-4" />
                    Upload Résumé (PDF)
                </Button>
            </DialogTrigger>
            <DialogContent className="sm:max-w-[600px]">
                <DialogHeader>
                    <DialogTitle>Extract Skills from Résumé</DialogTitle>
                </DialogHeader>

                {step === "upload" ? (
                    <div className="flex flex-col items-center justify-center p-8 border-2 border-dashed rounded-lg border-muted-foreground/25 bg-muted/5">
                        {loading ? (
                            <div className="flex flex-col items-center gap-4">
                                <Loader2 className="w-8 h-8 animate-spin text-primary" />
                                <p className="text-sm text-muted-foreground">Extracting skills from PDF...</p>
                            </div>
                        ) : (
                            <div className="flex flex-col items-center gap-4 text-center">
                                <div className="p-4 rounded-full bg-primary/10">
                                    <FileText className="w-8 h-8 text-primary" />
                                </div>
                                <div>
                                    <h3 className="font-semibold">Upload your résumé</h3>
                                    <p className="text-sm text-muted-foreground">PDF only, max 5MB</p>
                                </div>
                                <Button
                                    onClick={() => !loading && fileInputRef.current?.click()}
                                    disabled={loading}
                                >
                                    Choose File
                                </Button>
                                <input
                                    type="file"
                                    ref={fileInputRef}
                                    className="hidden"
                                    accept="application/pdf"
                                    onChange={handleFileChange}
                                    disabled={loading}
                                />
                            </div>
                        )}
                    </div>
                ) : (
                    <div className="space-y-6">
                        <div className="flex justify-between items-center">
                            <h4 className="text-sm font-medium text-muted-foreground">Review Extracted Skills</h4>
                            <div className="flex gap-2">
                                <Button variant="ghost" size="sm" onClick={handleSelectAll}>All</Button>
                                <Button variant="ghost" size="sm" onClick={handleDeselectAll}>None</Button>
                            </div>
                        </div>

                        <div className="flex flex-wrap gap-2 max-h-[300px] overflow-y-auto p-1">
                            {extractedSkills.map((skill) => {
                                const isAlreadyPresent = currentSkills.includes(skill);
                                const isSelected = selectedSkills.has(skill);

                                return (
                                    <Badge
                                        key={skill}
                                        variant={isSelected || isAlreadyPresent ? "default" : "outline"}
                                        className={`cursor-pointer hover:bg-primary/80 ${isAlreadyPresent ? "opacity-50 cursor-not-allowed" : ""}`}
                                        onClick={() => !isAlreadyPresent && toggleSkill(skill)}
                                    >
                                        {skill}
                                        {isAlreadyPresent && <Check className="w-3 h-3 ml-1" />}
                                        {!isAlreadyPresent && isSelected && <Check className="w-3 h-3 ml-1" />}
                                    </Badge>
                                );
                            })}
                        </div>

                        <div className="flex gap-2">
                            <Input
                                placeholder="Add missing skill..."
                                value={manualSkill}
                                onChange={(e) => setManualSkill(e.target.value)}
                                onKeyDown={(e) => e.key === "Enter" && handleAddManualSkill()}
                                className="flex-1"
                            />
                            <Button size="icon" variant="outline" onClick={handleAddManualSkill} className="shrink-0">
                                <Plus className="w-4 h-4" />
                            </Button>
                        </div>

                        <div className="text-xs text-muted-foreground">
                            {selectedSkills.size} new skills selected.
                        </div>
                    </div>
                )}

                <DialogFooter className="flex-col-reverse sm:flex-row gap-2">
                    {step === "review" && (
                        <>
                            <Button variant="outline" onClick={() => {
                                setStep("upload");
                                setFile(null);
                                setExtractedSkills([]);
                            }} disabled={loading}>
                                Cancel
                            </Button>
                            <Button
                                onClick={handleConfirm}
                                disabled={loading}
                                className="min-w-[140px] flex items-center justify-center gap-2"
                            >
                                {loading ? (
                                    <>
                                        <Loader2 className="w-4 h-4 animate-spin" />
                                        Saving...
                                    </>
                                ) : (
                                    "Add Selected"
                                )}
                            </Button>
                        </>
                    )}
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
};
