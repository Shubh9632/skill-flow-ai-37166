
# Strict Skill Whitelist & Role Definitions

# 1. Canonical Map (Normalization)
CANONICAL_MAP = {
    "js": "javascript",
    "ts": "typescript",
    "mango db": "mongodb",
    "mongo": "mongodb",
    "node": "node.js",
    "nodejs": "node.js",
    "node js": "node.js",
    "postgre": "postgresql",
    "postgres": "postgresql",
    "ml": "machine learning",
    "ai": "ai",
    "dm": "digital marketing",
    "seo marketing": "seo",
    "reactjs": "react",
    "react.js": "react",
    "react js": "react",
    "nextjs": "next.js",
    "next.js": "next.js",
    "next js": "next.js",
    "expressjs": "express",
    "express.js": "express",
    "express js": "express",
    "vuejs": "vue",
    "vue.js": "vue",
    "vue js": "vue",
    "angularjs": "angular",
    "angular.js": "angular",
    "golang": "go",
    "c#": "c#",
    "c++": "c++",
    "cpp": "c++",
    "c": "c",
    "python3": "python",
    "python2": "python",
    "java 8": "java",
    "java 11": "java",
    "java 17": "java",
    "html5": "html",
    "css3": "css",
    "es6": "javascript",
    "c++11": "c++",
    "c++14": "c++",
    "c++17": "c++",
    "c++20": "c++",
    ".net core": ".net",
    "dotnet": ".net",
    "aws": "aws",
    "amazon web services": "aws",
    "google cloud": "gcp",
    "google cloud platform": "gcp"
}

# 2. Domain Skills (Source of Truth)
DOMAIN_SKILLS = {
    "Frontend Development": [
        "html", "css", "javascript", "typescript", "react", "next.js", "angular", "vue.js",
        "svelte", "tailwind", "bootstrap", "sass", "less", "vite", "webpack",
        "redux", "zustand", "jquery", "figma", "three.js", "webgl", "accessibility", 
        "responsive design", "ui/ux", "adobe xd", "photoshop", "illustrator"
    ],
    "Backend Development": [
        "node.js", "express", "fastapi", "django", "flask", "spring boot", "spring", "hibernate",
        "laravel", "ruby on rails", "nestjs", "graphql", "rest api",
        "postgresql", "mysql", "mongodb", "redis", "sqlite", "cassandra", "oracle",
        "python", "java", "php", "ruby", "go", "rust", "c#", "c++", "c",
        "scala", "elixir", "rabbitmq", "kafka", "microservices", "system design",
        "data structures", "algorithms", "dsa"
    ],
    "Full Stack Development": [
        "frontend", "backend", "full stack", "api development",
        "jwt", "oauth", "rbac", "mern stack", "mean stack", "lamp stack"
    ],
    "DevOps / Cloud": [
        "docker", "kubernetes", "jenkins", "git", "github actions", "gitlab ci", "terraform",
        "ansible", "prometheus", "grafana",
        "aws", "azure", "gcp", "cloudformation", "linux", "nginx", "ci/cd", "devops",
        "bash", "shell", "perl", "circleci", "travis ci", "azure devops", "puppet", "chef", "elk stack"
    ],
    "Cybersecurity": [
        "cybersecurity", "linux security", "network security", "kali linux", "burp suite",
        "nessus", "metasploit", "owasp", "siem", "threat modeling", "penetration testing",
        "wireshark", "nmap", "cryptography", "incident response", "forensics"
    ],
    "Data Science / AI / ML": [
        "machine learning", "deep learning", "data science", "tensorflow", "pytorch",
        "scikit-learn", "numpy", "pandas", "matplotlib", "seaborn", "jupyter",
        "sql", "bigquery", "power bi", "tableau", "data visualization", "nlp", "ai",
        "r", "matlab", "spark", "hadoop", "airflow", "databricks", "excel"
    ],
    "Mobile App Development": [
        "flutter", "dart", "react native", "android", "kotlin", "swift", "ios", "firebase",
        "xamarin", "ionic", "objective-c"
    ],
    "IT Support / System Admin": [
        "it support", "troubleshooting", "hardware", "networking", "active directory",
        "windows server", "linux admin", "shell scripting", "tcp/ip", "system maintenance",
        "office 365", "virtualization", "vmware", "hyper-v", "citrix"
    ],
    "Business Administration (BBA)": [
        "management", "business analysis", "project management", "excel", "advanced excel",
        "presentation", "leadership", "communication", "operations", "consulting",
        "customer service", "client handling", "crm", "salesforce", "strategic planning", "risk management"
    ],
    "Accounting / Finance (BCom)": [
        "accounting", "tally", "gst", "finance", "auditing", "banking", "commerce",
        "cost accounting", "financial modeling", "income tax", "ms excel",
        "quickbooks", "xero", "financial analysis", "budgeting"
    ],
    "Marketing": [
        "marketing", "digital marketing", "seo", "sem", "smm", "content writing",
        "content creation", "google ads", "meta ads", "email marketing", "market research",
        "branding", "social media management", "google analytics", "copywriting", "public relations", "brand management"
    ],
    "HR / Admin": [
        "hr", "recruitment", "talent acquisition", "payroll", "hr analytics",
        "onboarding", "employee relations", "attendance management",
        "human resources information system", "hris", "conflict resolution", "performance management"
    ],
    "Operations / Supply Chain": [
        "supply chain", "logistics", "procurement", "inventory management",
        "warehouse management", "erp", "sap", "operations management",
        "six sigma", "lean manufacturing", "quality control"
    ],
    "Mechanical Engineering": [
        "autocad", "solidworks", "catia", "ansys", "creo", "thermodynamics", "fluid mechanics",
        "manufacturing", "mechanical design", "cad", "cam", "cae",
        "abaqus", "gd&t", "matlab"
    ],
    "Electrical / Electronics": [
        "embedded systems", "plc", "scada", "pcb design", "microcontrollers", "arduino",
        "raspberry pi", "power electronics", "electrical machines", "vlsi",
        "matlab", "simulink", "iot", "automation",
        "fpga", "verilog", "vhdl", "circuit design"
    ],
    "Quality Assurance (QA)": [
        "manual testing", "automation testing", "selenium", "junit", "testng", "cypress", "playwright",
        "postman", "soapui", "jira", "bug tracking", "performance testing", "jmeter", "loadrunner"
    ],
    "Product Management": [
        "product management", "agile", "scrum", "kanban", "jira", "confluence", "roadmap planning",
        "user stories", "market analysis", "product lifecycle", "mvp", "ab testing"
    ],
    "UI/UX Design": [
        "ui design", "ux design", "wireframing", "prototyping", "user research", "interaction design",
        "figma", "sketch", "adobe xd", "invision", "zeplin", "usability testing", "information architecture"
    ],
    "Network Engineering": [
        "ccna", "ccnp", "routing", "switching", "firewalls", "vpn", "lan", "wan", "tcp/ip",
        "network security", "cisco", "juniper", "wireshark", "network troubleshooting"
    ],
    "Database Administration": [
        "database administration", "sql", "backup", "recovery", "performance tuning", "replication",
        "clustering", "oracle", "sql server", "mysql", "postgresql", "etl", "data warehousing"
    ],
    "Soft Skills": [
        "communication", "teamwork", "problem solving", "leadership", "time management",
        "critical thinking", "analytical skills", "documentation", "adaptability", "creativity"
    ]
}

# 3. Allowed Skills (Whitelist)
# Flatten all lists into a single set for O(1) lookup
ALLOWED_SKILLS = set()
for skills in DOMAIN_SKILLS.values():
    for skill in skills:
        ALLOWED_SKILLS.add(skill)

# 4. Role Definitions (for Analysis)
# Constructing this dynamically or statically. Statically is clearer for description editing.
ROLE_DEFINITIONS = [
    {
        "name": "Frontend Developer",
        "description": "Build responsive and interactive user interfaces for web applications.",
        "requiredSkills": DOMAIN_SKILLS["Frontend Development"],
        "categories": [{"name": "Frontend", "skills": DOMAIN_SKILLS["Frontend Development"]}]
    },
    {
        "name": "Backend Developer",
        "description": "Design server-side logic, databases, and APIs for scalable applications.",
        "requiredSkills": DOMAIN_SKILLS["Backend Development"],
        "categories": [{"name": "Backend", "skills": DOMAIN_SKILLS["Backend Development"]}]
    },
    {
        "name": "Full Stack Developer",
        "description": "Master both frontend and backend technologies for complete solution delivery.",
        "requiredSkills": DOMAIN_SKILLS["Full Stack Development"] + ["react", "node.js", "python", "sql"], # Adding some core ones
        "categories": [{"name": "Full Stack", "skills": DOMAIN_SKILLS["Full Stack Development"]}]
    },
    {
        "name": "DevOps Engineer",
        "description": "Streamline development and operations with CI/CD, cloud, and automation.",
        "requiredSkills": DOMAIN_SKILLS["DevOps / Cloud"],
        "categories": [{"name": "DevOps", "skills": DOMAIN_SKILLS["DevOps / Cloud"]}]
    },
    {
        "name": "Cybersecurity Analyst",
        "description": "Protect systems and networks from digital attacks and ensure data security.",
        "requiredSkills": DOMAIN_SKILLS["Cybersecurity"],
        "categories": [{"name": "Security", "skills": DOMAIN_SKILLS["Cybersecurity"]}]
    },
    {
        "name": "Data Scientist / AI Engineer",
        "description": "Analyze complex data and build AI models to drive decision making.",
        "requiredSkills": DOMAIN_SKILLS["Data Science / AI / ML"],
        "categories": [{"name": "Data & AI", "skills": DOMAIN_SKILLS["Data Science / AI / ML"]}]
    },
    {
        "name": "Mobile App Developer",
        "description": "Create native or cross-platform mobile applications for iOS and Android.",
        "requiredSkills": DOMAIN_SKILLS["Mobile App Development"],
        "categories": [{"name": "Mobile", "skills": DOMAIN_SKILLS["Mobile App Development"]}]
    },
    {
        "name": "IT Support Specialist",
        "description": "Maintain computer systems, troubleshoot issues, and provide technical support.",
        "requiredSkills": DOMAIN_SKILLS["IT Support / System Admin"],
        "categories": [{"name": "IT Support", "skills": DOMAIN_SKILLS["IT Support / System Admin"]}]
    },
    {
        "name": "Business Analyst / Manager",
        "description": "Analyze business processes and lead projects to improve organizational efficiency.",
        "requiredSkills": DOMAIN_SKILLS["Business Administration (BBA)"],
        "categories": [{"name": "Business", "skills": DOMAIN_SKILLS["Business Administration (BBA)"]}]
    },
    {
        "name": "Accountant / Finance Analyst",
        "description": "Manage financial records, audits, and taxation for individuals or organizations.",
        "requiredSkills": DOMAIN_SKILLS["Accounting / Finance (BCom)"],
        "categories": [{"name": "Finance", "skills": DOMAIN_SKILLS["Accounting / Finance (BCom)"]}]
    },
    {
        "name": "Digital Marketer",
        "description": "Promote brands and products through digital channels and market research.",
        "requiredSkills": DOMAIN_SKILLS["Marketing"],
        "categories": [{"name": "Marketing", "skills": DOMAIN_SKILLS["Marketing"]}]
    },
    {
        "name": "HR Specialist",
        "description": "Manage recruitment, employee relations, and organizational culture.",
        "requiredSkills": DOMAIN_SKILLS["HR / Admin"],
        "categories": [{"name": "HR", "skills": DOMAIN_SKILLS["HR / Admin"]}]
    },
    {
        "name": "Operations Manager",
        "description": "Oversee supply chain, logistics, and daily operations for efficiency.",
        "requiredSkills": DOMAIN_SKILLS["Operations / Supply Chain"],
        "categories": [{"name": "Operations", "skills": DOMAIN_SKILLS["Operations / Supply Chain"]}]
    },
    {
        "name": "Mechanical Engineer",
        "description": "Design, analyze, and manufacture mechanical systems and machinery.",
        "requiredSkills": DOMAIN_SKILLS["Mechanical Engineering"],
        "categories": [{"name": "Mechanical", "skills": DOMAIN_SKILLS["Mechanical Engineering"]}]
    },
    {
        "name": "Electrical / Electronics Engineer",
        "description": "Design and maintain electrical systems, circuits, and electronic devices.",
        "requiredSkills": DOMAIN_SKILLS["Electrical / Electronics"],
        "categories": [{"name": "Electrical", "skills": DOMAIN_SKILLS["Electrical / Electronics"]}]
    },
    {
        "name": "QA Automation Engineer",
        "description": "Ensure software quality through automated testing and bug tracking.",
        "requiredSkills": DOMAIN_SKILLS["Quality Assurance (QA)"],
        "categories": [{"name": "QA", "skills": DOMAIN_SKILLS["Quality Assurance (QA)"]}]
    },
    {
        "name": "Product Manager",
        "description": "Guide the success of a product and lead the cross-functional team that is responsible for improving it.",
        "requiredSkills": DOMAIN_SKILLS["Product Management"],
        "categories": [{"name": "Product", "skills": DOMAIN_SKILLS["Product Management"]}]
    },
    {
        "name": "UI/UX Designer",
        "description": "Design user-friendly interfaces and enhance user experience.",
        "requiredSkills": DOMAIN_SKILLS["UI/UX Design"],
        "categories": [{"name": "Design", "skills": DOMAIN_SKILLS["UI/UX Design"]}]
    },
    {
        "name": "Network Engineer",
        "description": "Design, implement, and manage networking systems.",
        "requiredSkills": DOMAIN_SKILLS["Network Engineering"],
        "categories": [{"name": "Network", "skills": DOMAIN_SKILLS["Network Engineering"]}]
    },
    {
        "name": "Database Administrator",
        "description": "Manage and maintain database servers and ensure data integrity.",
        "requiredSkills": DOMAIN_SKILLS["Database Administration"],
        "categories": [{"name": "Database", "skills": DOMAIN_SKILLS["Database Administration"]}]
    }
]
