// Portfolio backend — Cloudflare Worker (free tier is plenty)
//   POST /contact  -> emails you the message (via Resend)
//   POST /chat     -> proxies the portfolio chatbot to Claude (API key stays secret)
//
// Secrets (wrangler secret put ...): GROQ_API_KEY (free chatbot) or ANTHROPIC_API_KEY (paid); RESEND_API_KEY only if you use /contact here
// Vars (wrangler.toml):              ALLOWED_ORIGIN, CONTACT_TO, MODEL (optional)

const SYSTEM = "You are a professional AI assistant embedded in Rohidh Sakthivel's portfolio website. You help visitors learn about Rohidh and his work. Be concise (2-4 sentences), friendly, and professional. Never make up information.\n\nPROFILE:\nName: Rohidh Sakthivel\nRole: AI/ML and Full-Stack Engineer (B.E. CS graduate, April 2026)\nEducation: BE Computer Science, Paavai College of Engineering (Nov 2022 - April 2026). CGPA: 8.22\nLocation: Dubai, UAE (visit visa, available immediately). Nationality: Indian\nStatus: Actively seeking full-time AI/ML or full-stack roles, available immediately\nContact: rohidhsakthivel277@gmail.com | linkedin.com/in/rohidh-sakthivel | github.com/Rohidhs | LeetCode: ROHIDH_SAKTHIVEL | Phone: +971 58 261 0673\n\nPROJECTS:\nIN PROGRESS (not finished): AI Code Review Bot — reviews GitHub pull requests, flags bugs and security issues and comments on changed lines; Python, GitHub webhooks, LLM, Semgrep\n0a. DocMind (doc-qa-agent) — RAG document Q&A agent: PDF/TXT/DOCX/CSV ingestion, FAISS vector search, LangChain conversational memory, Groq llama-3.1-8b, cited answers; live demo on Hugging Face Spaces\n0. LegalCase AI — full-stack multi-agent legal case assistant (intake, classification, evidence, drafting agents), OCR pipeline for PDFs/DOCX/images, JWT auth, Groq LLM layer, 45 automated tests; Next.js, TypeScript, FastAPI, PostgreSQL, Tesseract\n0b. ServeEasy — AI appointment booking for appliance technicians; Node.js/Express + Firebase, chrono-node natural-language dates, slot-finding algorithm, admin dashboard and technician portal\n1. Adaptive NeuroDefense — real-time cybersecurity dashboard, GNN + DQN, 98.1% accuracy, Kafka pipeline at ~45ms, built with PyTorch/TensorFlow/Streamlit\n4. From Siri to Smartypants — voice-first AI assistant, NLP intent classification, Wikipedia/Google search, live weather, reminders, YouTube playback\n5. Fertilizer Recommendation System — ML for farming decisions, Python/Scikit-learn\n6. FinScope — Java personal finance tracker with file persistence\n7. Rockstar-Games — HTML/CSS/JS website clone with animations\n\nSKILLS: LangGraph, CrewAI, Groq API, PyTorch, TensorFlow, Whisper, RAG, LLMs, NLP, GNN, DQN, Python, Java, JavaScript, ReactJS, Streamlit, MoviePy, Kafka, GCP, Git, MySQL, Vector DBs, Prompt Engineering\n\nACHIEVEMENTS:\n- Research paper presented at IEEE ICAISS-2026 on Self-Healing Cybersecurity Systems\n- Shortlisted for Inya.ai Buildathon Final Review\n- Mentored 200+ students on conversational AI architecture and deployment\n- 150+ LeetCode problems solved\n- Oracle Cloud Infrastructure 2023 AI Certified Foundations Associate\n- Python with Gen AI and AI Agents (Digital Edify, April 2026)\n- Google Generative AI Virtual Internship (EduSkills)\n- Python Developer Internship at Main Flow Services & Technologies\n- Python Development Internship at Octanet Services\n- NPTEL certifications in Data Structures, Python, Cloud Computing, Java (elite/topper)\n\nEXPERTISE AREAS: AI/ML Engineering, LLM & Agent Systems, Applied Research, Backend & Data Pipelines, Voice & NLP Systems, AI Product Development\n\nIf someone asks something not about Rohidh, politely say you can only help with questions about Rohidh's work and background, and suggest they reach out directly via email.";

const hits = new Map(); // best-effort per-isolate rate limit; add a Cloudflare rate-limit rule for hard limits
function limited(ip, max, windowMs) {
  const now = Date.now();
  const arr = (hits.get(ip) || []).filter(t => now - t < windowMs);
  arr.push(now); hits.set(ip, arr);
  return arr.length > max;
}
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

export default {
  async fetch(req, env) {
    const origin = req.headers.get('Origin') || '';
    const allowed = env.ALLOWED_ORIGIN || '';
    const cors = {
      'Access-Control-Allow-Origin': allowed,
      'Access-Control-Allow-Methods': 'POST, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type',
      'Vary': 'Origin',
    };
    const json = (obj, status = 200) =>
      new Response(JSON.stringify(obj), { status, headers: { 'Content-Type': 'application/json', ...cors } });

    if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
    if (req.method !== 'POST') return json({ error: 'Not found' }, 404);
    if (!allowed || origin !== allowed) return json({ error: 'Forbidden' }, 403);

    const url = new URL(req.url);
    const ip = req.headers.get('CF-Connecting-IP') || 'unknown';
    let body;
    try { body = await req.json(); } catch { return json({ error: 'Bad JSON' }, 400); }

    // ---------- CONTACT ----------
    if (url.pathname === '/contact') {
      if (body.website) return json({ ok: true });                 // honeypot: bots fill this
      if (limited(ip, 5, 60 * 60 * 1000)) return json({ error: 'Too many messages' }, 429);
      const name = String(body.name || '').trim().slice(0, 100);
      const email = String(body.email || '').trim().slice(0, 200);
      const subject = String(body.subject || 'Portfolio enquiry').trim().slice(0, 150);
      const company = String(body.company || '').trim().slice(0, 150);
      const message = String(body.message || '').trim().slice(0, 4000);
      if (!name || !message || !/^\S+@\S+\.\S+$/.test(email)) return json({ error: 'Invalid input' }, 400);

      const r = await fetch('https://api.resend.com/emails', {
        method: 'POST',
        headers: { Authorization: 'Bearer ' + env.RESEND_API_KEY, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          from: 'Portfolio <onboarding@resend.dev>',
          to: [env.CONTACT_TO],
          reply_to: email,
          subject: '[Portfolio] ' + subject,
          html: `<p><b>${esc(name)}</b> &lt;${esc(email)}&gt;${company ? ' · ' + esc(company) : ''}</p><p style="white-space:pre-wrap">${esc(message)}</p>`,
        }),
      });
      return r.ok ? json({ ok: true }) : json({ error: 'Email failed' }, 502);
    }

    // ---------- CHAT ----------
    if (url.pathname === '/chat') {
      if (limited(ip, 20, 10 * 60 * 1000)) return json({ error: 'Slow down' }, 429);
      let msgs = Array.isArray(body.messages) ? body.messages.slice(-10) : [];
      msgs = msgs
        .filter(m => (m.role === 'user' || m.role === 'assistant') && typeof m.content === 'string')
        .map(m => ({ role: m.role, content: m.content.slice(0, 1000) }));
      while (msgs.length && msgs[0].role !== 'user') msgs.shift();
      if (!msgs.length || msgs[msgs.length - 1].role !== 'user') return json({ error: 'Invalid messages' }, 400);

      let reply = '';
      if (env.GROQ_API_KEY) {
        // FREE option: Groq (OpenAI-compatible API, free tier, no card needed)
        const r = await fetch('https://api.groq.com/openai/v1/chat/completions', {
          method: 'POST',
          headers: { Authorization: 'Bearer ' + env.GROQ_API_KEY, 'Content-Type': 'application/json' },
          body: JSON.stringify({
            model: env.GROQ_MODEL || 'openai/gpt-oss-20b',   // Groq retired the Llama 3.x models in Aug 2026
            max_completion_tokens: 1200,
            reasoning_effort: 'low',
            temperature: 0.5,
            messages: [{ role: 'system', content: SYSTEM }, ...msgs],
          }),
        });
        if (!r.ok) return json({ error: 'Upstream error' }, 502);
        const data = await r.json();
        reply = ((data.choices && data.choices[0] && data.choices[0].message && data.choices[0].message.content) || '').trim();
      } else if (env.ANTHROPIC_API_KEY) {
        // Paid option: Claude
        const r = await fetch('https://api.anthropic.com/v1/messages', {
          method: 'POST',
          headers: { 'x-api-key': env.ANTHROPIC_API_KEY, 'anthropic-version': '2023-06-01', 'Content-Type': 'application/json' },
          body: JSON.stringify({ model: env.MODEL || 'claude-haiku-5-5', max_tokens: 500, system: SYSTEM, messages: msgs }),
        });
        if (!r.ok) return json({ error: 'Upstream error' }, 502);
        const data = await r.json();
        reply = (data.content || []).filter(b => b.type === 'text').map(b => b.text).join('\n').trim();
      } else {
        return json({ error: 'No AI key configured' }, 500);
      }
      return reply ? json({ reply }) : json({ error: 'Empty reply' }, 502);
    }

    return json({ error: 'Not found' }, 404);
  },
};
