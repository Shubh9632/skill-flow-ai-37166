import { Link } from "react-router-dom";

interface LogoProps {
  size?: "sm" | "md" | "lg" | "xl";
  linkTo?: string;
  className?: string;
}

const sizeMap = {
  sm: "text-xl",
  md: "text-3xl",
  lg: "text-4xl",
  xl: "text-6xl md:text-7xl lg:text-8xl",
};

const iconSizeMap = {
  sm: "w-6 h-6",
  md: "w-8 h-8",
  lg: "w-10 h-10",
  xl: "w-14 h-14",
};

const LogoIcon = ({ className = "w-8 h-8" }: { className?: string }) => (
  <svg
    viewBox="0 0 64 64"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    className={className}
  >
    <defs>
      <linearGradient id="logoBg" x1="0" y1="0" x2="64" y2="64" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#6366f1" />
        <stop offset="100%" stopColor="#8b5cf6" />
      </linearGradient>
      <linearGradient id="logoArrow" x1="20" y1="32" x2="44" y2="32" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#22d3ee" />
        <stop offset="100%" stopColor="#a78bfa" />
      </linearGradient>
    </defs>
    <rect width="64" height="64" rx="14" fill="url(#logoBg)" />
    <text x="10" y="44" fontFamily="system-ui, sans-serif" fontWeight="800" fontSize="36" fill="white">S</text>
    <path d="M34 24 L46 32 L34 40" stroke="url(#logoArrow)" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" fill="none" />
    <text x="42" y="44" fontFamily="system-ui, sans-serif" fontWeight="800" fontSize="28" fill="#22d3ee">J</text>
  </svg>
);

const LogoText = ({ size = "md" }: { size?: "sm" | "md" | "lg" | "xl" }) => (
  <span className={`font-heading font-bold ${sizeMap[size]} leading-tight`}>
    SKILL<span className="text-primary">2</span>JOB
    <span className="text-secondary">-AI</span>
  </span>
);

const Logo = ({ size = "md", linkTo, className = "" }: LogoProps) => {
  const content = (
    <div className={`flex items-center gap-2 ${className}`}>
      <LogoIcon className={iconSizeMap[size]} />
      <LogoText size={size} />
    </div>
  );

  if (linkTo) {
    return (
      <Link to={linkTo} className="transition-transform hover:scale-[1.02]">
        {content}
      </Link>
    );
  }

  return content;
};

export { Logo, LogoIcon, LogoText };
export default Logo;
