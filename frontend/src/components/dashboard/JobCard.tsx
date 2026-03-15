import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ExternalLink, MapPin, Clock, Building2, DollarSign, Briefcase } from "lucide-react";

export interface Job {
  id: string;
  title: string;
  company: string;
  location: string;
  posted_at?: string;
  posted_age?: string;
  salary?: string;
  tags: string[];
  url: string;
  source: string;
  description?: string;
  working_type?: string;
}

interface JobCardProps {
  job: Job;
  onApply: (job: Job) => void;
}

export const JobCard = ({ job, onApply }: JobCardProps) => {
  return (
    <div className="p-4 rounded-lg border border-border/50 bg-card/50 hover:bg-card/80 transition-colors group">
      <div className="flex flex-wrap justify-between items-start gap-3">
        <div className="space-y-1 min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-semibold text-lg group-hover:text-primary transition-colors break-words">
              {job.title}
            </h3>
            {job.source === 'jsearch' && (
              <Badge variant="secondary" className="text-[10px] h-5 px-1.5 shrink-0">
                Live
              </Badge>
            )}
          </div>
          <div className="flex items-center gap-2 text-muted-foreground text-sm">
            <Building2 className="w-4 h-4 shrink-0" />
            <span className="truncate">{job.company}</span>
          </div>
        </div>
        <Button size="sm" onClick={() => onApply(job)} className="shrink-0">
          Apply
          <ExternalLink className="w-4 h-4 ml-2" />
        </Button>
      </div>

      <div className="mt-4 flex flex-wrap gap-4 text-sm text-muted-foreground">
        <div className="flex items-center gap-1.5">
          <MapPin className="w-4 h-4" />
          <span>{job.location || 'Remote'}</span>
        </div>
        {job.working_type && (
          <div className="flex items-center gap-1.5">
            <Briefcase className="w-4 h-4" />
            <span>{job.working_type}</span>
          </div>
        )}
        {job.salary && (
          <div className="flex items-center gap-1.5">
            <DollarSign className="w-4 h-4" />
            <span>{job.salary}</span>
          </div>
        )}
        <div className="flex items-center gap-1.5">
          <Clock className="w-4 h-4" />
          <span>{job.posted_age || 'Recently'}</span>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        {job.tags.slice(0, 6).map((tag, index) => (
          <Badge key={index} variant="outline" className="bg-background/50">
            {tag}
          </Badge>
        ))}
        {job.tags.length > 6 && (
          <Badge variant="outline" className="bg-background/50">
            +{job.tags.length - 6} more
          </Badge>
        )}
      </div>
    </div>
  );
};
