import { useState, FormEvent } from "react";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { useToast } from "@/hooks/use-toast";
import { Job } from "./JobCard";
import { Upload } from "lucide-react";

interface JobApplicationModalProps {
  job: Job | null;
  open: boolean;
  onClose: () => void;
}

export const JobApplicationModal = ({ job, open, onClose }: JobApplicationModalProps) => {
  const { toast } = useToast();
  const [formData, setFormData] = useState({
    fullName: "",
    email: "",
    message: "",
    resume: null as File | null
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    
    console.log("Application submitted:", {
      job: job?.title,
      company: job?.company,
      applicant: formData
    });

    toast({
      title: "Application Submitted!",
      description: `Your application for ${job?.title} at ${job?.company} has been submitted successfully.`,
    });

    setFormData({
      fullName: "",
      email: "",
      message: "",
      resume: null
    });
    
    onClose();
  };

  if (!job) return null;

  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="glass-card border-primary/20 max-w-md">
        <DialogHeader>
          <DialogTitle className="text-xl">
            Apply for {job.title}
          </DialogTitle>
          <p className="text-sm text-muted-foreground">{job.company}</p>
        </DialogHeader>
        
        <form onSubmit={handleSubmit} className="space-y-4 pt-4">
          <div className="space-y-2">
            <Label htmlFor="fullName">Full Name *</Label>
            <Input
              id="fullName"
              required
              value={formData.fullName}
              onChange={(e) => setFormData({ ...formData, fullName: e.target.value })}
              placeholder="John Doe"
            />
          </div>

          <div className="space-y-2">
            <Label htmlFor="email">Email *</Label>
            <Input
              id="email"
              type="email"
              required
              value={formData.email}
              onChange={(e) => setFormData({ ...formData, email: e.target.value })}
              placeholder="john@example.com"
            />
          </div>

          <div className="space-y-2">
            <Label htmlFor="resume">Resume *</Label>
            <div className="relative">
              <Input
                id="resume"
                type="file"
                required
                accept=".pdf,.doc,.docx"
                onChange={(e) => setFormData({ ...formData, resume: e.target.files?.[0] || null })}
                className="cursor-pointer"
              />
              <Upload className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground pointer-events-none" />
            </div>
            <p className="text-xs text-muted-foreground">PDF, DOC, or DOCX (max 5MB)</p>
          </div>

          <div className="space-y-2">
            <Label htmlFor="message">Cover Letter / Message</Label>
            <Textarea
              id="message"
              value={formData.message}
              onChange={(e) => setFormData({ ...formData, message: e.target.value })}
              placeholder="Tell us why you're a great fit..."
              rows={4}
            />
          </div>

          <div className="flex gap-3 pt-2">
            <Button type="button" variant="outline" onClick={onClose} className="flex-1">
              Cancel
            </Button>
            <Button type="submit" variant="gradient" className="flex-1">
              Submit Application
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
};
