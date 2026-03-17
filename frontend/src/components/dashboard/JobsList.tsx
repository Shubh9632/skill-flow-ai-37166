import { useState, useEffect, useCallback } from "react";
import { Card } from "@/components/ui/card";
import { JobCard, Job } from "./JobCard";
import { api, getErrorMessage } from "@/services/api";
import { useToast } from "@/hooks/use-toast";
import { Skeleton } from "@/components/ui/skeleton";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Search, Filter, X } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { useAuth } from "@clerk/clerk-react";

import { Switch } from "@/components/ui/switch";

interface JobsListProps {
    skills: string[];
    role?: string;
    preferences?: {
        prefer_internships?: boolean;
        country?: string;
    };
    userCountry?: string;
}

export const JobsList = ({ skills, role, preferences, userCountry }: JobsListProps) => {
    const { toast } = useToast();
    const [searchParams, setSearchParams] = useSearchParams();
    const { getToken } = useAuth(); // ADDED: Access Clerk getToken

    const [jobs, setJobs] = useState<Job[]>([]);
    const [loading, setLoading] = useState(false);
    const [showFilters, setShowFilters] = useState(false);

    // Initialize prefer_internships from profile or default to true
    const [preferInternships, setPreferInternships] = useState(
        preferences?.prefer_internships ?? true
    );

    // Filter State
    const [filters, setFilters] = useState({
        q: searchParams.get("q") || "",
        location: searchParams.get("location") || "",
        country: searchParams.get("country") || userCountry || "IN",
        type: searchParams.get("type") || "both",
        employment: searchParams.get("employment") || "",
        salary_min: searchParams.get("salary_min") || "",
        salary_max: searchParams.get("salary_max") || "",
        recency: searchParams.get("recency") || "all",
        remote_only: searchParams.get("remote_only") === "true",
        sort: searchParams.get("sort") || "newest"
    });

    // Debounce logic
    const [debouncedFilters, setDebouncedFilters] = useState(filters);

    useEffect(() => {
        const timer = setTimeout(() => {
            setDebouncedFilters(filters);
        }, 400);
        return () => clearTimeout(timer);
    }, [filters]);

    // Update URL when debounced filters change and (re)fetch jobs
    useEffect(() => {
        const params: Record<string, string> = {};
        Object.entries(debouncedFilters).forEach(([key, value]) => {
            if (value && value !== "both" && value !== "all") {
                params[key] = value.toString();
            }
        });
        setSearchParams(params);
        void fetchJobs();
    }, [debouncedFilters, role, preferInternships]);

    const fetchJobs = async () => {
        // If user hasn't provided any skills yet and we don't have a target role,
        // avoid hitting the backend and just show the empty-state message.
        if (!role && (!skills || skills.length === 0)) {
            setJobs([]);
            return;
        }

        if (loading) return; // Prevent concurrent fetches from rapid filter changes
        setLoading(true);
        try {
            const token = await getToken(); // ADDED: Get Clerk token
            const apiFilters = {
                ...debouncedFilters,
                salary_min: debouncedFilters.salary_min ? parseInt(debouncedFilters.salary_min) : undefined,
                salary_max: debouncedFilters.salary_max ? parseInt(debouncedFilters.salary_max) : undefined,
                prefer_internships: preferInternships
            };

            let response;
            if (role) {
                response = await api.getJobsByRole(role, apiFilters, token);
            } else {
                response = await api.getJobs(skills, apiFilters, token);
            }
            setJobs(response.items || []);
        } catch (error: unknown) {
            console.error("Failed to fetch jobs:", error);
            toast({
                title: "Error Fetching Jobs",
                description: getErrorMessage(error),
                variant: "destructive",
            });
        } finally {
            setLoading(false);
        }
    };

    const handleFilterChange = (key: string, value: string | number | boolean) => {
        setFilters(prev => ({ ...prev, [key]: value }));
    };

    const clearFilters = () => {
        setFilters({
            q: "",
            location: "",
            country: userCountry || "IN",
            type: "both",
            employment: "",
            salary_min: "",
            salary_max: "",
            recency: "all",
            remote_only: false,
            sort: "newest"
        });
    };

    const handleApply = (job: Job) => {
        if (job.url) {
            window.open(job.url, "_blank");
        }
    };

    return (
        <Card className="glass-card p-6">
            <div className="flex flex-col gap-4 mb-6">
                <div className="flex flex-col gap-3">
                    <h2 className="font-heading text-xl">
                        {role ? `Jobs for ${role}` : "Job Opportunities"}
                    </h2>
                    <div className="flex flex-wrap items-center gap-3">
                        <div className="flex items-center space-x-2">
                            <Switch
                                id="internships-mode"
                                checked={preferInternships}
                                onCheckedChange={setPreferInternships}
                            />
                            <Label htmlFor="internships-mode" className="cursor-pointer">Internships first</Label>
                        </div>
                        <Button
                            variant="outline"
                            size="sm"
                            onClick={() => setShowFilters(!showFilters)}
                            className="gap-2 ml-auto"
                        >
                            <Filter className="w-4 h-4" />
                            Filters
                        </Button>
                    </div>
                </div>

                {/* Filter Bar */}
                {showFilters && (
                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 p-4 bg-muted/30 rounded-lg border border-border/50 animate-in fade-in slide-in-from-top-2">
                        {/* Search */}
                        <div className="space-y-2">
                            <Label>Keywords</Label>
                            <div className="relative">
                                <Search className="absolute left-2 top-2.5 h-4 w-4 text-muted-foreground" />
                                <Input
                                    placeholder="Search..."
                                    value={filters.q}
                                    onChange={(e) => handleFilterChange("q", e.target.value)}
                                    className="pl-8"
                                />
                            </div>
                        </div>

                        {/* Location */}
                        <div className="space-y-2">
                            <Label>Location</Label>
                            <Input
                                placeholder="City, State"
                                value={filters.location}
                                onChange={(e) => handleFilterChange("location", e.target.value)}
                            />
                        </div>

                        {/* Country */}
                        <div className="space-y-2">
                            <Label>Country (ISO)</Label>
                            <Input
                                placeholder="IN, US..."
                                value={filters.country}
                                maxLength={2}
                                className="uppercase"
                                onChange={(e) => handleFilterChange("country", e.target.value.toUpperCase())}
                            />
                        </div>

                        {/* Type */}
                        <div className="space-y-2">
                            <Label>Type</Label>
                            <Select value={filters.type} onValueChange={(v) => handleFilterChange("type", v)}>
                                <SelectTrigger>
                                    <SelectValue placeholder="Type" />
                                </SelectTrigger>
                                <SelectContent>
                                    <SelectItem value="both">All Types</SelectItem>
                                    <SelectItem value="job">Job</SelectItem>
                                    <SelectItem value="internship">Internship</SelectItem>
                                </SelectContent>
                            </Select>
                        </div>

                        {/* Recency */}
                        <div className="space-y-2">
                            <Label>Posted</Label>
                            <Select value={filters.recency} onValueChange={(v) => handleFilterChange("recency", v)}>
                                <SelectTrigger>
                                    <SelectValue placeholder="Any time" />
                                </SelectTrigger>
                                <SelectContent>
                                    <SelectItem value="all">Any time</SelectItem>
                                    <SelectItem value="24h">Last 24 hours</SelectItem>
                                    <SelectItem value="3days">Last 3 days</SelectItem>
                                    <SelectItem value="week">Last week</SelectItem>
                                    <SelectItem value="month">Last month</SelectItem>
                                </SelectContent>
                            </Select>
                        </div>

                        {/* Salary Min */}
                        <div className="space-y-2">
                            <Label>Min Salary</Label>
                            <Input
                                type="number"
                                placeholder="0"
                                value={filters.salary_min}
                                onChange={(e) => handleFilterChange("salary_min", e.target.value)}
                            />
                        </div>

                        {/* Salary Max */}
                        <div className="space-y-2">
                            <Label>Max Salary</Label>
                            <Input
                                type="number"
                                placeholder="Max"
                                value={filters.salary_max}
                                onChange={(e) => handleFilterChange("salary_max", e.target.value)}
                            />
                        </div>

                        {/* Sort */}
                        <div className="space-y-2">
                            <Label>Sort By</Label>
                            <Select value={filters.sort} onValueChange={(v) => handleFilterChange("sort", v)}>
                                <SelectTrigger>
                                    <SelectValue placeholder="Sort" />
                                </SelectTrigger>
                                <SelectContent>
                                    <SelectItem value="newest">Newest</SelectItem>
                                    <SelectItem value="salary_desc">Salary (High-Low)</SelectItem>
                                    <SelectItem value="salary_asc">Salary (Low-High)</SelectItem>
                                </SelectContent>
                            </Select>
                        </div>

                        {/* Remote Checkbox & Reset */}
                        <div className="flex items-end gap-4">
                            <div className="flex items-center space-x-2 mb-3">
                                <Checkbox
                                    id="remote"
                                    checked={filters.remote_only}
                                    onCheckedChange={(c) => handleFilterChange("remote_only", c)}
                                />
                                <Label htmlFor="remote">Remote Only</Label>
                            </div>
                            <Button
                                variant="ghost"
                                size="sm"
                                onClick={clearFilters}
                                className="mb-1 ml-auto text-muted-foreground hover:text-destructive"
                            >
                                <X className="w-4 h-4 mr-1" />
                                Reset
                            </Button>
                        </div>
                    </div>
                )}
            </div>

            {loading ? (
                <div className="space-y-4">
                    {[1, 2, 3].map((i) => (
                        <div key={i} className="p-4 rounded-lg border border-border/50 bg-card/50">
                            <div className="flex justify-between">
                                <div className="space-y-2 flex-1 mr-4">
                                    <Skeleton className="h-5 w-3/4" />
                                    <Skeleton className="h-4 w-1/2" />
                                </div>
                                <Skeleton className="h-9 w-20 shrink-0" />
                            </div>
                            <div className="mt-4 flex gap-4">
                                <Skeleton className="h-4 w-1/4" />
                                <Skeleton className="h-4 w-1/4" />
                            </div>
                        </div>
                    ))}
                </div>
            ) : jobs.length > 0 ? (
                <div className="space-y-4">
                    {jobs.map((job) => (
                        <JobCard
                            key={job.id}
                            job={job}
                            onApply={handleApply}
                        />
                    ))}
                </div>
            ) : (
                <div className="text-center py-12">
                    <p className="text-muted-foreground mb-4">
                        {!role
                            ? "Analyze your skills to see relevant job opportunities"
                            : "No jobs found matching your filters. Try relaxing your location or 'Internships first' toggle."}
                    </p>
                    <div className="flex flex-col items-center gap-2">
                        {role && (
                            <Button variant="outline" size="sm" onClick={() => void fetchJobs()} className="gap-2">
                                <Search className="w-4 h-4" />
                                Retry Search
                            </Button>
                        )}
                        {role && (
                            <Button variant="link" size="sm" onClick={clearFilters}>
                                Clear All Filters
                            </Button>
                        )}
                    </div>
                </div>
            )}
        </Card>
    );
};
