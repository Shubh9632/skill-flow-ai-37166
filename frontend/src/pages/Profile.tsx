import React, { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "@clerk/clerk-react";
import { api, UserProfile } from "@/services/api";
import { useToast } from "@/hooks/use-toast";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import {
    User, LogOut, Save, Sparkles, Loader2, MapPin, Briefcase, Globe,
    Github, Linkedin, Link as LinkIcon, X, Edit2, ArrowLeft, Plus, Upload
} from "lucide-react";

export default function Profile() {
    const navigate = useNavigate();
    const { toast } = useToast();
    const { getToken } = useAuth();
    const [loading, setLoading] = useState(true);
    const [saving, setSaving] = useState(false);
    const [isEditing, setIsEditing] = useState(false);
    const [skills, setSkills] = useState<string[]>([]);
    const [newSkill, setNewSkill] = useState("");
    const [email, setEmail] = useState("");

    const [profile, setProfile] = useState<UserProfile>({
        full_name: "",
        headline: "",
        about: "",
        location: "",
        country: "IN",
        experience_years: 0,
        work_type: "onsite",
        salary_expectation: { min: "", max: "" },
        links: { github: "", linkedin: "", portfolio: "" },
        preferences: { prefer_internships: true, country: "IN" }
    });

    const loadProfile = async () => {
        // Safety timeout
        const timeoutId = setTimeout(() => {
            if (loading) {
                console.warn("Profile: Loading timed out after 7s. Forcing loading to false.");
                setLoading(false);
            }
        }, 7000);

        try {
            console.log("Profile: Starting load...");
            setLoading(true);
            const token = await getToken().catch(err => {
                console.error("Profile: getToken failed", err);
                return null;
            });

            console.log("Profile: Fetching data from /api/v1/auth/me...");
            const userData = await api.getMe(token).catch(err => {
                console.error("Profile: api.getMe failed", err);
                return null;
            });

            if (userData) {
                console.log("Profile: Data received successfully");
                setEmail(userData.email || "");
                setSkills(userData.skills || []);

                if (userData.profile) {
                    setProfile({
                        ...userData.profile,
                        full_name: userData.profile.full_name || "",
                        country: userData.profile.country || "IN",
                        preferences: {
                            prefer_internships: userData.profile.preferences?.prefer_internships ?? true,
                            country: userData.profile.preferences?.country || userData.profile.country || "IN"
                        },
                        salary_expectation: {
                            min: userData.profile.salary_expectation?.min || "",
                            max: userData.profile.salary_expectation?.max || ""
                        },
                        links: {
                            github: userData.profile.links?.github || "",
                            linkedin: userData.profile.links?.linkedin || "",
                            portfolio: userData.profile.links?.portfolio || ""
                        }
                    });
                }
            } else {
                console.warn("Profile: No user data received from API");
            }
        } catch (error) {
            console.error("Profile: Critical load error:", error);
            toast({
                title: "Error",
                description: "Failed to load profile data",
                variant: "destructive"
            });
        } finally {
            console.log("Profile: Finishing load");
            setLoading(false);
            clearTimeout(timeoutId);
        }
    };

    useEffect(() => {
        loadProfile();
    }, []);

    const handleSave = async () => {
        setSaving(true);
        try {
            const cleanProfile = {
                ...profile,
                experience_years: parseInt(String(profile.experience_years || 0)),
                salary_expectation: {
                    min: parseInt(String(profile.salary_expectation?.min || 0)),
                    max: parseInt(String(profile.salary_expectation?.max || 0))
                }
            };

            const token = await getToken();
            const updatedProfile = await api.updateProfile(cleanProfile, token);
            const updatedSkills = await api.updateSkills(skills, token);

            setProfile(updatedProfile);
            setSkills(updatedSkills.skills || []);
            setIsEditing(false);
            toast({
                title: "Success",
                description: "Profile and skills updated successfully"
            });
        } catch (error) {
            console.error("Save failed:", error);
            toast({
                title: "Error",
                description: "Failed to save profile",
                variant: "destructive"
            });
        } finally {
            setSaving(false);
        }
    };

    const handleAddSkill = () => {
        if (newSkill && !skills.includes(newSkill)) {
            setSkills([...skills, newSkill]);
            setNewSkill("");
        }
    };

    const handleRemoveSkill = (skillToRemove: string) => {
        setSkills(skills.filter(skill => skill !== skillToRemove));
    };

    const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>, type: "avatar" | "resume") => {
        const file = e.target.files?.[0];
        if (!file) return;

        try {
            const token = await getToken();
            const res = await api.uploadFile(file, type, token);
            setProfile((prev) => ({
                ...prev,
                [type === "avatar" ? "avatar_url" : "resume_url"]: res.url
            }));
            toast({
                title: "Success",
                description: `${type === "avatar" ? "Avatar" : "Resume"} uploaded`
            });
        } catch (error) {
            toast({
                title: "Error",
                description: "Upload failed",
                variant: "destructive"
            });
        }
    };

    if (loading) {
        return (
            <div className="flex justify-center items-center min-h-screen">
                <Loader2 className="w-8 h-8 animate-spin text-primary" />
            </div>
        );
    }

    return (
        <div className="container mx-auto px-4 py-8 max-w-4xl">
            <Button variant="ghost" className="mb-6" onClick={() => navigate("/dashboard")}>
                <ArrowLeft className="w-4 h-4 mr-2" /> Back to Dashboard
            </Button>

            <div className="flex justify-between items-center mb-6">
                <h1 className="text-3xl font-heading font-bold">My Profile</h1>
                {!isEditing ? (
                    <Button onClick={() => setIsEditing(true)}>
                        <Edit2 className="w-4 h-4 mr-2" /> Edit Profile
                    </Button>
                ) : (
                    <div className="flex gap-2">
                        <Button variant="outline" onClick={() => { setIsEditing(false); loadProfile(); }}>
                            <X className="w-4 h-4 mr-2" /> Cancel
                        </Button>
                        <Button onClick={handleSave} disabled={saving}>
                            {saving ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Save className="w-4 h-4 mr-2" />}
                            Save Changes
                        </Button>
                    </div>
                )}
            </div>

            <div className="grid gap-8">
                {/* Basic Info */}
                <Card className="p-6 glass-card">
                    <div className="flex flex-col md:flex-row gap-6 items-start">
                        <div className="relative group">
                            <div className="w-32 h-32 rounded-full overflow-hidden bg-secondary/20 border-2 border-primary/20">
                                {profile.avatar_url ? (
                                    <img src={profile.avatar_url} alt="Profile" className="w-full h-full object-cover" />
                                ) : (
                                    <div className="w-full h-full flex items-center justify-center text-4xl font-bold text-muted-foreground">
                                        {profile.full_name?.[0] || email[0]?.toUpperCase()}
                                    </div>
                                )}
                            </div>
                            {isEditing && (
                                <label className="absolute inset-0 flex items-center justify-center bg-black/50 opacity-0 group-hover:opacity-100 transition-opacity cursor-pointer rounded-full text-white">
                                    <Upload className="w-6 h-6" />
                                    <input type="file" className="hidden" accept="image/*" onChange={(e) => handleFileUpload(e, "avatar")} />
                                </label>
                            )}
                        </div>

                        <div className="flex-1 space-y-4 w-full">
                            <div className="grid md:grid-cols-2 gap-4">
                                <div className="space-y-2">
                                    <label className="text-sm font-medium text-muted-foreground">Full Name</label>
                                    {isEditing ? (
                                        <Input
                                            value={profile.full_name}
                                            onChange={e => setProfile({ ...profile, full_name: e.target.value })}
                                            placeholder="Your Name"
                                        />
                                    ) : (
                                        <h2 className="text-2xl font-bold">{profile.full_name || "Name not set"}</h2>
                                    )}
                                </div>
                                <div className="space-y-2">
                                    <label className="text-sm font-medium text-muted-foreground">Headline</label>
                                    {isEditing ? (
                                        <Input
                                            value={profile.headline}
                                            onChange={e => setProfile({ ...profile, headline: e.target.value })}
                                            placeholder="Software Engineer | React Developer"
                                        />
                                    ) : (
                                        <p className="text-lg text-muted-foreground">{profile.headline || "No headline"}</p>
                                    )}
                                </div>
                            </div>

                            <div className="grid md:grid-cols-2 gap-4">
                                <div className="space-y-2">
                                    <label className="text-sm font-medium text-muted-foreground">Country (ISO Code)</label>
                                    {isEditing ? (
                                        <Input
                                            value={profile.country}
                                            onChange={e => setProfile({ ...profile, country: e.target.value.toUpperCase().slice(0, 2) })}
                                            placeholder="IN, US, UK..."
                                            maxLength={2}
                                        />
                                    ) : (
                                        <div className="flex items-center gap-2 text-muted-foreground">
                                            <Globe className="w-4 h-4" />
                                            {profile.country || "IN"}
                                        </div>
                                    )}
                                </div>
                                <div className="space-y-2">
                                    <label className="text-sm font-medium text-muted-foreground">Location</label>
                                    {isEditing ? (
                                        <Input
                                            value={profile.location}
                                            onChange={e => setProfile({ ...profile, location: e.target.value })}
                                            placeholder="City, Country"
                                        />
                                    ) : (
                                        <div className="flex items-center gap-2 text-muted-foreground">
                                            <MapPin className="w-4 h-4" />
                                            {profile.location || "Location not set"}
                                        </div>
                                    )}
                                </div>
                            </div>
                        </div>
                    </div>
                </Card>

                {/* Preferences */}
                <Card className="p-6 glass-card">
                    <h3 className="text-xl font-bold mb-4">Preferences</h3>
                    <div className="flex items-center justify-between">
                        <div className="space-y-0.5">
                            <Label htmlFor="internship-mode">Prioritize Internships</Label>
                            <p className="text-sm text-muted-foreground">
                                Show internship opportunities first in job search results
                            </p>
                        </div>
                        {isEditing ? (
                            <Switch
                                id="internship-mode"
                                checked={profile.preferences?.prefer_internships}
                                onCheckedChange={(checked) => setProfile({
                                    ...profile,
                                    preferences: { ...profile.preferences, prefer_internships: checked }
                                })}
                            />
                        ) : (
                            <Badge variant={profile.preferences?.prefer_internships ? "default" : "secondary"}>
                                {profile.preferences?.prefer_internships ? "Yes" : "No"}
                            </Badge>
                        )}
                    </div>
                </Card>

                {/* Skills */}
                <Card className="p-6 glass-card">
                    <h3 className="text-xl font-bold mb-4">Skills</h3>
                    <div className="flex flex-wrap gap-2 mb-4">
                        {skills.map((skill) => (
                            <Badge key={skill} variant="secondary" className="text-sm py-1 px-3">
                                {skill}
                                {isEditing && (
                                    <button onClick={() => handleRemoveSkill(skill)} className="ml-2 hover:text-destructive">
                                        <X className="w-3 h-3" />
                                    </button>
                                )}
                            </Badge>
                        ))}
                    </div>
                    {isEditing && (
                        <div className="flex gap-2 max-w-sm">
                            <Input
                                value={newSkill}
                                onChange={(e) => setNewSkill(e.target.value)}
                                placeholder="Add a skill..."
                                onKeyDown={(e) => e.key === "Enter" && handleAddSkill()}
                            />
                            <Button size="sm" onClick={handleAddSkill}>
                                <Plus className="w-4 h-4" />
                            </Button>
                        </div>
                    )}
                </Card>

                {/* About */}
                <Card className="p-6 glass-card">
                    <h3 className="text-xl font-bold mb-4">About</h3>
                    {isEditing ? (
                        <div className="space-y-2">
                            <Textarea
                                value={profile.about}
                                onChange={e => setProfile({ ...profile, about: e.target.value })}
                                placeholder="Tell us about yourself..."
                                className="min-h-[150px]"
                            />
                            <p className="text-xs text-muted-foreground text-right">{profile.about?.length || 0}/1200</p>
                        </div>
                    ) : (
                        <p className="whitespace-pre-wrap text-muted-foreground">
                            {profile.about || "No description added yet."}
                        </p>
                    )}
                </Card>

                {/* Details Grid */}
                <div className="grid md:grid-cols-2 gap-6">
                    {/* Work Preferences */}
                    <Card className="p-6 glass-card space-y-4">
                        <h3 className="text-xl font-bold flex items-center gap-2">
                            <Briefcase className="w-5 h-5" /> Work Preferences
                        </h3>

                        <div className="space-y-4">
                            <div className="space-y-1">
                                <label className="text-sm font-medium text-muted-foreground">Work Type</label>
                                {isEditing ? (
                                    <Select value={profile.work_type} onValueChange={v => setProfile({ ...profile, work_type: v })}>
                                        <SelectTrigger><SelectValue /></SelectTrigger>
                                        <SelectContent>
                                            <SelectItem value="onsite">On-site</SelectItem>
                                            <SelectItem value="remote">Remote</SelectItem>
                                            <SelectItem value="hybrid">Hybrid</SelectItem>
                                        </SelectContent>
                                    </Select>
                                ) : (
                                    <p className="capitalize">{profile.work_type || "Not specified"}</p>
                                )}
                            </div>

                            <div className="space-y-1">
                                <label className="text-sm font-medium text-muted-foreground">Experience (Years)</label>
                                {isEditing ? (
                                    <Input
                                        type="number"
                                        value={profile.experience_years}
                                        onChange={e => setProfile({ ...profile, experience_years: e.target.value })}
                                    />
                                ) : (
                                    <p>{profile.experience_years || 0} years</p>
                                )}
                            </div>
                        </div>
                    </Card>

                    {/* Links & Resume */}
                    <Card className="p-6 glass-card space-y-4">
                        <h3 className="text-xl font-bold flex items-center gap-2">
                            <LinkIcon className="w-5 h-5" /> Links & Resume
                        </h3>

                        <div className="space-y-3">
                            <div className="flex items-center gap-3">
                                <Github className="w-5 h-5" />
                                {isEditing ? (
                                    <Input
                                        value={profile.links?.github}
                                        onChange={e => setProfile({ ...profile, links: { ...profile.links, github: e.target.value } })}
                                        placeholder="GitHub URL"
                                    />
                                ) : (
                                    profile.links?.github ? <a href={profile.links.github} target="_blank" rel="noopener noreferrer" className="text-primary hover:underline">GitHub Profile</a> : <span className="text-muted-foreground">Not added</span>
                                )}
                            </div>
                            <div className="flex items-center gap-3">
                                <Linkedin className="w-5 h-5" />
                                {isEditing ? (
                                    <Input
                                        value={profile.links?.linkedin}
                                        onChange={e => setProfile({ ...profile, links: { ...profile.links, linkedin: e.target.value } })}
                                        placeholder="LinkedIn URL"
                                    />
                                ) : (
                                    profile.links?.linkedin ? <a href={profile.links.linkedin} target="_blank" rel="noopener noreferrer" className="text-primary hover:underline">LinkedIn Profile</a> : <span className="text-muted-foreground">Not added</span>
                                )}
                            </div>
                            <div className="flex items-center gap-3">
                                <Globe className="w-5 h-5" />
                                {isEditing ? (
                                    <Input
                                        value={profile.links?.portfolio}
                                        onChange={e => setProfile({ ...profile, links: { ...profile.links, portfolio: e.target.value } })}
                                        placeholder="Portfolio URL"
                                    />
                                ) : (
                                    profile.links?.portfolio ? <a href={profile.links.portfolio} target="_blank" rel="noopener noreferrer" className="text-primary hover:underline">Portfolio</a> : <span className="text-muted-foreground">Not added</span>
                                )}
                            </div>
                        </div>

                        <div className="pt-4 border-t border-border/50">
                            <label className="text-sm font-medium mb-2 block">Resume</label>
                            {isEditing ? (
                                <Input type="file" accept=".pdf" onChange={(e) => handleFileUpload(e, "resume")} />
                            ) : (
                                profile.resume_url ? (
                                    <Button variant="outline" className="w-full" onClick={() => window.open(profile.resume_url, "_blank")}>
                                        Download Resume
                                    </Button>
                                ) : (
                                    <p className="text-sm text-muted-foreground">No resume uploaded</p>
                                )
                            )}
                        </div>
                    </Card>
                </div>
            </div>
        </div>
    );
}
