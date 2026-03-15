import { useState, useRef, useEffect } from "react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Send, Bot, User, Loader2 } from "lucide-react";
import { api, getErrorMessage } from "@/services/api";
import { useToast } from "@/hooks/use-toast";
import ReactMarkdown from "react-markdown";
import { useAuth } from "@clerk/clerk-react";

interface Message {
    role: "user" | "assistant";
    content: string;
}

const ExpandableMessage = ({ content }: { content: string }) => {
    const [expanded, setExpanded] = useState(false);
    const shouldTruncate = content.length > 4000;
    const displayContent = shouldTruncate && !expanded ? content.slice(0, 4000) + "..." : content;

    return (
        <div>
            <ReactMarkdown
                components={{
                    a: ({ node, ...props }) => <a {...props} target="_blank" rel="noopener noreferrer" className="text-primary underline" />
                }}
            >
                {displayContent}
            </ReactMarkdown>
            {shouldTruncate && (
                <Button
                    variant="link"
                    size="sm"
                    onClick={() => setExpanded(!expanded)}
                    className="mt-2 p-0 h-auto font-semibold"
                >
                    {expanded ? "Show less" : "Show more"}
                </Button>
            )}
        </div>
    );
};

export const CareerChat = () => {
    const { toast } = useToast();
    const { getToken } = useAuth();
    const [messages, setMessages] = useState<Message[]>([
        { role: "assistant", content: "Hi! I'm your AI career coach. Ask me about career advice, or say 'find jobs' to see open roles." }
    ]);
    const [input, setInput] = useState("");
    const [loading, setLoading] = useState(false);
    const scrollRef = useRef<HTMLDivElement>(null);

    useEffect(() => {
        if (scrollRef.current) {
            scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
        }
    }, [messages]);

    const handleSend = async () => {
        // Guard: must have content and no request in flight (prevents double-submission)
        if (!input.trim() || loading) return;

        const userMsg: Message = { role: "user", content: input };
        setMessages(prev => [...prev, userMsg]);
        setInput("");
        setLoading(true);

        try {
            // Send conversation history + new message
            const apiMessages = [...messages, userMsg].map(m => ({ role: m.role, content: m.content }));

            const token = await getToken();
            console.log("Sending chat request to /chat", { messages: apiMessages.length });
            const response = await api.chat(apiMessages, token);
            console.log("Received chat response", response);

            const botMsg: Message = {
                role: "assistant",
                content: response.reply
            };

            setMessages(prev => [...prev, botMsg]);
        } catch (error: unknown) {
            console.error("Chat error:", error);
            toast({
                title: "Message Failed",
                description: getErrorMessage(error),
                variant: "destructive",
            });
        } finally {
            setLoading(false);
        }
    };

    const handleKeyDown = (e: React.KeyboardEvent) => {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            handleSend();
        }
    };

    return (
        <Card className="glass-card flex flex-col h-[450px] sm:h-[600px] border-primary/20 overflow-hidden">
            <div className="p-4 border-b border-border/50 bg-primary/5 flex items-center gap-2">
                <Bot className="w-5 h-5 text-primary" />
                <h3 className="font-heading text-lg">Career Coach AI</h3>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-4" ref={scrollRef}>
                {messages.map((msg, idx) => (
                    <div key={idx} className={`flex gap-3 ${msg.role === "user" ? "flex-row-reverse" : ""}`}>
                        <div className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 ${msg.role === "user" ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground"
                            }`}>
                            {msg.role === "user" ? <User className="w-4 h-4" /> : <Bot className="w-4 h-4" />}
                        </div>

                        <div className={`flex flex-col gap-2 max-w-[80%]`}>
                            <div className={`p-3 rounded-lg text-sm ${msg.role === "user"
                                ? "bg-primary text-primary-foreground rounded-tr-none"
                                : "bg-muted/50 text-foreground rounded-tl-none prose prose-sm dark:prose-invert max-w-none"
                                }`}>
                                {msg.role === "user" ? (
                                    msg.content
                                ) : (
                                    <ExpandableMessage content={msg.content} />
                                )}
                            </div>
                        </div>
                    </div>
                ))}

                {loading && (
                    <div className="flex gap-3">
                        <div className="w-8 h-8 rounded-full bg-muted text-muted-foreground flex items-center justify-center shrink-0">
                            <Bot className="w-4 h-4" />
                        </div>
                        <div className="bg-muted/50 p-3 rounded-lg rounded-tl-none">
                            <Loader2 className="w-4 h-4 animate-spin" />
                        </div>
                    </div>
                )}
            </div>

            <div className="p-4 border-t border-border/50 bg-background/50 backdrop-blur-sm">
                <div className="flex gap-2">
                    <Textarea
                        value={input}
                        onChange={(e) => setInput(e.target.value)}
                        onKeyDown={handleKeyDown}
                        placeholder="Ask about career advice or find jobs..."
                        className="min-h-[50px] max-h-[150px] resize-none"
                        disabled={loading}
                    />
                    <Button
                        onClick={handleSend}
                        disabled={loading || !input.trim()}
                        size="icon"
                        className="h-[50px] w-11 sm:w-[50px] shrink-0"
                        aria-label={loading ? "Sending..." : "Send message"}
                    >
                        {loading ? (
                            <Loader2 className="w-5 h-5 animate-spin" />
                        ) : (
                            <Send className="w-5 h-5" />
                        )}
                    </Button>
                </div>
                <div className="text-xs text-muted-foreground mt-2 text-center">
                    AI can make mistakes. Check important info.
                </div>
            </div>
        </Card>
    );
};
