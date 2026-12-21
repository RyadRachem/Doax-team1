"""Export presentation flow diagrams as editable Mermaid and standalone SVG."""
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parents[2]/"docs"/"diagrams"
COLORS = {"recruiter":"#00785A","evaluator":"#205EBA","assessor":"#BD520C",
          "agent":"#504198","service":"#304461"}
FLOWS = [
 ("architecture","System architecture","Access and storage boundaries",[
 ("recruiter","Recruiter","Searches for job-related evidence"),
 ("evaluator","Internal evaluator","Reviews one assigned application"),
 ("assessor","Assessor","Reviews evidence for an assigned interview"),
 ("agent","Evidence API","Checks identity, assignment, stage and rubric"),
 ("service","Local retrieval","E5 and Chroma with SQLite keyword search"),
 ("agent","Verified answer","Citations and anonymous claim ordering"),
 ("service","Audit history","Private run and action records")]),
 ("request","Request lifecycle","Backend application scope and UI streaming require integration",[
 ("recruiter","Submit a question","Bearer token and recruitment ID"),
 ("service","Verify identity","GET /auth/me and role policy"),
 ("agent","List authorized tools","Intersect stage rules and current scope"),
 ("agent","Validate tool arguments","Reject unknown fields and writes"),
 ("service","Check current permissions","Restrict both indexes before retrieval"),
 ("agent","Verify and release","Check quotes and refresh permissions"),
 ("service","Frontend handoff","Structured JSON today, streaming planned")]),
 ("confirmation","Propose and confirm","Local posting demo with a separate human confirmation",[
 ("recruiter","Request a posting edit","No modification yet"),
 ("agent","Return preview","Bind actor, action and expected version"),
 ("recruiter","Confirm in the UI","Separate authenticated request"),
 ("service","Recheck authority","Reject expired, repeated or stale changes"),
 ("service","Save posting and audit","One transaction records the new version"),
 ("agent","Return trace","Show who confirmed and what changed")]),
 ("orchestration","Orchestration lifecycle","Planned team workflow, not a measured production result",[
 ("recruiter","Request interviews","Provide recruitment and shortlist"),
 ("agent","Plan within limits","Set finite steps and replans"),
 ("service","Check availability","Use fresh backend assignments"),
 ("agent","Resolve conflicts","Replan or pause at the limit"),
 ("recruiter","Review proposed slots","Explicit approval before execution"),
 ("assessor","Receive interview questions","Generate only after approval")]),
 ("schedule-a","Run A · Initial schedule","Planned integration with the scheduling branch",[
 ("recruiter","Choose shortlist","Confirm the recruitment scope"),
 ("evaluator","Check evaluation criteria","Identify required interview skills"),
 ("assessor","Match qualified assessors","Check current availability"),
 ("agent","Propose feasible slots","Keep existing commitments"),
 ("recruiter","Confirm proposal","Review affected candidates"),
 ("service","Persist and notify","Track each confirmed change")]),
 ("withdrawal-b","Run B · Withdrawal","Planned integration with the scheduling branch",[
 ("assessor","Withdraw availability","Identify affected interviews"),
 ("service","Recheck conflicts","Preserve unrelated appointments"),
 ("agent","Find an alternative","Verify qualifications and availability"),
 ("recruiter","Confirm replacement","Review the exact change"),
 ("service","Replace the slot","Release the old reservation"),
 ("agent","Notify once and record","One message per affected candidate")]),
 ("intake","CV ingestion","Local data and evidence provenance",[
 ("service","Accept PDF","Validate size, format and SHA-256"),
 ("agent","Parse pages","Use local OCR on blank pages"),
 ("agent","Filter and flag","Remove protected fields and detect injection"),
 ("service","Store versioned profile","Keep evidence and page references"),
 ("agent","Embed passages locally","Use versioned E5 collections"),
 ("service","Check backend mapping","Unmapped documents remain in staging"),
 ("recruiter","Search linked records","Use only currently authorized applications")]),
 ("guardrails","Guardrail layers","Reject missing authorization and unverifiable evidence",[
 ("service","Identity","Verify the bearer token with the backend"),
 ("agent","Input","Rate, size, fairness and instruction checks"),
 ("service","Scope","Validate role, stage and assigned IDs"),
 ("agent","Retrieval","Filter Chroma and SQLite before ranking"),
 ("agent","Output","Check claims, citations and protected fields"),
 ("service","Release and audit","Recheck access and record the run")]),
 ("demo","Jury walkthrough","Local demonstrations with explicit mock boundaries",[
 ("recruiter","Search for Power BI","Show a verified quote and its offsets"),
 ("evaluator","Review a gap","Distinguish training from work experience"),
 ("agent","Show access controls","Reject a revoked assignment"),
 ("service","Compare rubric versions","Flag the older evaluation in R1"),
 ("recruiter","Confirm a posting change","Demonstrate the owner-only trace"),
 ("service","Review measured results","Explain the scope of each benchmark")])
]


def generate(number, name, title, subtitle, steps):
    edges = [(i,i+1) for i in range(len(steps)-1)]
    if name=="architecture":
        edges = [(0,3),(1,3),(2,3),(3,4),(4,5),(5,6)]
    lines = ["flowchart TD"]+[f'  n{i}["{label}"]:::{role}' for i,(role,label,_) in enumerate(steps)]
    lines += [f"  n{i} --> n{j}" for i,j in edges]
    lines += [f"  classDef {role} fill:{color},color:#fff,stroke:{color}" for role,color in COLORS.items()]
    (OUT/(name+".mmd")).write_text("\n".join(lines)+"\n",encoding="utf-8")
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 900" font-family="Segoe UI,Arial,sans-serif">',
           '<rect width="960" height="900" fill="#F3F6FA"/>',
           f'<text x="48" y="50" font-size="17" fill="#504198" letter-spacing="3">DOXA   /   {number:02}</text>',
           f'<text x="48" y="104" font-size="40" font-weight="700" fill="#182945">{title}</text>',
           f'<text x="48" y="142" font-size="21" fill="#465873">{subtitle}</text>']
    for i,(role,label,detail) in enumerate(steps):
        y = 176+i*101
        color = COLORS[role]
        if name=="architecture" and i<3:
            svg.append(f'<path d="M48 {y+40} H25 V519 H48" stroke="#8BA0B4" fill="none" stroke-width="3"/>')
        elif i<len(steps)-1:
            svg.append(f'<path d="M86 {y+80}v21m-6 -7l6 7 6 -7" fill="none" stroke="#637895" stroke-width="3"/>')
        svg.append(f'<rect x="48" y="{y}" width="862" height="80" rx="12" fill="white"/>'
                   f'<rect x="48" y="{y}" width="174" height="80" rx="12" fill="{color}"/>'
                   f'<text x="135" y="{y+48}" text-anchor="middle" fill="white" font-size="18">{role.upper()}</text>'
                   f'<text x="246" y="{y+32}" fill="#182945" font-weight="700" font-size="23">{escape(label)}</text>'
                   f'<text x="246" y="{y+61}" fill="#435675" font-size="19">{escape(detail)}</text>')
    (OUT/(name+".svg")).write_text("".join(svg)+"</svg>",encoding="utf-8")


if __name__ == "__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    for i,flow in enumerate(FLOWS,1):
        generate(i,*flow)
