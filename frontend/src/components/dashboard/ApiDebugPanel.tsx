import { useState, useEffect } from "react";
import { getDebugInfo } from "@/services/api";
import { Activity, Database, Server, X } from "lucide-react";

export const ApiDebugPanel = () => {
    const [open, setOpen] = useState(false);
    const [info, setInfo] = useState(getDebugInfo());

    useEffect(() => {
        if (!open) return;
        const interval = setInterval(() => {
            setInfo(getDebugInfo());
        }, 1000);
        return () => clearInterval(interval);
    }, [open]);

    if (!open) {
        return (
            <button
                onClick={() => setOpen(true)}
                className="fixed bottom-4 left-4 z-50 p-2 bg-black/80 text-white rounded-full shadow-lg hover:bg-black/90 transition-all font-mono text-xs flex items-center gap-2"
                title="API Cache & Network Debug"
            >
                <Activity className="w-4 h-4" />
                <span className="hidden sm:inline">Network: {info.activeRequests}</span>
            </button>
        );
    }

    return (
        <div className="fixed bottom-4 left-4 z-50 w-80 max-h-[80vh] overflow-y-auto bg-black border border-white/20 text-green-400 p-4 rounded-lg shadow-2xl font-mono text-xs">
            <div className="flex items-center justify-between mb-4 border-b border-white/20 pb-2">
                <div className="flex items-center gap-2 font-bold text-white">
                    <Server className="w-4 h-4" />
                    API Client Debug
                </div>
                <button onClick={() => setOpen(false)} className="text-white/50 hover:text-white">
                    <X className="w-4 h-4" />
                </button>
            </div>

            <div className="space-y-4">
                {/* Metrics */}
                <div className="grid grid-cols-3 gap-2 text-white/80">
                    <div className="bg-white/10 p-2 rounded">
                        <div className="text-[10px] uppercase opacity-70">Active</div>
                        <div className="text-xl font-bold text-white">{info.activeRequests}</div>
                    </div>
                    <div className="bg-white/10 p-2 rounded">
                        <div className="text-[10px] uppercase opacity-70">Queued</div>
                        <div className="text-xl font-bold text-white">{info.queuedRequests}</div>
                    </div>
                    <div className="bg-white/10 p-2 rounded">
                        <div className="text-[10px] uppercase opacity-70">Deduplicating</div>
                        <div className="text-xl font-bold text-white">{info.inFlightCount}</div>
                    </div>
                </div>

                {/* Cache Stats */}
                <div className="bg-white/5 p-2 rounded border border-white/10">
                    <div className="flex items-center gap-2 mb-2 text-white/90 font-semibold border-b border-white/10 pb-1">
                        <Database className="w-3 h-3" /> LRU Cache
                    </div>
                    <div>Entries: <span className="text-white">{info.cacheSize} / {info.cacheMaxSize}</span></div>
                    {info.cacheSize > 0 && (
                        <div className="mt-2 pt-2 border-t border-white/10">
                            <div className="text-[10px] text-white/50 mb-1">Tag Index</div>
                            {Object.entries(info.tagIndex).map(([tag, keys]) => (
                                <div key={tag} className="flex justify-between">
                                    <span className="text-blue-300">#{tag}</span>
                                    <span className="text-white/70">{(keys as string[]).length} items</span>
                                </div>
                            ))}
                        </div>
                    )}
                </div>

                {/* In Flight keys */}
                {info.inFlightCount > 0 && (
                    <div className="bg-orange-500/10 border border-orange-500/20 p-2 rounded">
                        <div className="text-orange-400 text-[10px] mb-1">Deduplicating:</div>
                        {info.inFlightKeys.map(k => (
                            <div key={k} className="truncate text-[10px] text-orange-200" title={k}>
                                {k.split(':')[0]} {k.split(':')[1]}
                            </div>
                        ))}
                    </div>
                )}
            </div>
        </div>
    );
};
