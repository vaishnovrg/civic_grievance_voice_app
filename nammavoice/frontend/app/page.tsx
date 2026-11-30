"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { api, ChatResponse, Complaint, Config, Conversation, errorMessage, speechAudio } from "./lib";

const SESSION_KEY = "nammavoice-session";
const steps = ["category", "locality", "street", "landmark", "duration", "urgency", "review", "complete"];
const stageNames: Record<string, string> = {
  category: "பிரச்சினை", locality: "பகுதி", street: "தெரு", landmark: "அடையாளம்",
  duration: "காலம்", urgency: "முக்கியத்துவம்", review: "சரிபார்ப்பு", complete: "பதிவு",
};

function Icon({ name, className = "" }: { name: string; className?: string }) {
  const paths: Record<string, React.ReactNode> = {
    mic: <><rect x="9" y="2" width="6" height="12" rx="3" /><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8" /></>,
    water: <path d="M12 3S5 10 5 15a7 7 0 0 0 14 0c0-5-7-12-7-12ZM8 15a4 4 0 0 0 4 4" />,
    garbage: <><path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7" /></>,
    sewage: <><path d="M4 3v8a5 5 0 0 0 5 5h6v5M10 3v6a1 1 0 0 0 1 1h4a6 6 0 0 1 6 6v5M2 3h10M13 21h10" /></>,
    road: <><path d="m6 3-3 18M18 3l3 18M12 3v3M12 10v4M12 18v3" /></>,
    streetlight: <><path d="M8 22V7a4 4 0 0 1 4-4h3M12 8h8l-1-5h-6l-1 5ZM5 22h6M16 11v2M21 10l1 2" /></>,
    track: <><path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0Z" /><circle cx="12" cy="10" r="3" /></>,
    arrow: <path d="M4 12h16m-6-6 6 6-6 6" />,
    shield: <><path d="m12 2 8 4v6c0 5-8 10-8 10S4 17 4 12V6l8-4Z" /><path d="m8 12 3 3 5-6" /></>,
    volume: <><path d="m11 4-6 5H2v6h3l6 5V4ZM15 8a6 6 0 0 1 0 8M18 4a11 11 0 0 1 0 16" /></>,
    stop: <rect x="5" y="5" width="14" height="14" rx="3" />,
    draft: <><path d="M14 2H5v20h14V7l-5-5ZM14 2v6h5M8 12h8M8 16h6" /></>,
    plus: <path d="M12 5v14M5 12h14" />,
  };
  return <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name] ?? paths.mic}</svg>;
}

export default function Home() {
  const [config, setConfig] = useState<Config | null>(null);
  const [session, setSession] = useState<Conversation | null>(null);
  const [token, setToken] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [voiceWarning, setVoiceWarning] = useState("");
  const [autoRead, setAutoRead] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [speechLoading, setSpeechLoading] = useState(false);
  const [tab, setTab] = useState<"talk" | "track">("talk");
  const [complaints, setComplaints] = useState<Complaint[]>([]);
  const [registration, setRegistration] = useState<ChatResponse["registration"]>(null);
  const [reference, setReference] = useState("");
  const [accessCode, setAccessCode] = useState("");
  const [tracked, setTracked] = useState<Complaint | null>(null);
  const audioContext = useRef<AudioContext | null>(null);
  const audioSource = useRef<AudioBufferSourceNode | null>(null);
  const speechAbort = useRef<AbortController | null>(null);
  const playbackId = useRef(0);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const lock = useRef(false);
  const pendingRequest = useRef<{ text: string; id: string } | null>(null);
  const initialized = useRef(false);

  const stopSpeech = useCallback(() => {
    playbackId.current += 1;
    speechAbort.current?.abort();
    speechAbort.current = null;
    if (audioSource.current) {
      audioSource.current.onended = null;
      audioSource.current.stop();
      audioSource.current.disconnect();
      audioSource.current = null;
    }
    setSpeaking(false);
    setSpeechLoading(false);
  }, []);

  const speak = useCallback(async (message: string) => {
    stopSpeech();
    const currentId = playbackId.current;
    const controller = new AbortController();
    speechAbort.current = controller;
    setVoiceWarning("");
    setSpeechLoading(true);
    try {
      if (!token) throw new Error("Wait for the conversation to load, then try again.");
      if (!("AudioContext" in window)) throw new Error("This browser does not support audio playback. Try a current browser.");
      audioContext.current ??= new AudioContext();
      const context = audioContext.current;
      await context.resume();
      if (currentId !== playbackId.current) return;
      if (context.state !== "running") throw new Error("Audio is blocked. Allow sound for this site and click Hear reply again.");
      const bytes = await speechAudio(message, token, controller.signal);
      if (currentId !== playbackId.current) return;
      const buffer = await context.decodeAudioData(bytes);
      if (currentId !== playbackId.current) return;
      const source = context.createBufferSource();
      source.buffer = buffer;
      source.connect(context.destination);
      source.onended = () => {
        source.disconnect();
        if (currentId === playbackId.current) {
          audioSource.current = null;
          setSpeaking(false);
        }
      };
      source.start();
      audioSource.current = source;
      speechAbort.current = null;
      setSpeechLoading(false);
      setSpeaking(true);
    } catch (failure) {
      if (currentId !== playbackId.current) return;
      speechAbort.current = null;
      setSpeechLoading(false);
      setSpeaking(false);
      setAutoRead(false);
      setVoiceWarning(`தமிழ் குரல் இயக்க முடியவில்லை. Automatic reading is off; retry Hear reply. ${errorMessage(failure)}`);
    }
  }, [token, stopSpeech]);

  useEffect(() => {
    return () => {
      stopSpeech();
      if (audioContext.current && audioContext.current.state !== "closed") {
        void audioContext.current.close();
      }
      audioContext.current = null;
    };
  }, [stopSpeech]);

  const initialize = useCallback(async () => {
    setBusy(true);
    setError("");
    try {
      const configuration = await api<Config>("/config");
      setConfig(configuration);
      let saved = localStorage.getItem(SESSION_KEY);
      let current: Conversation;
      if (saved) {
        current = await api<Conversation>("/session", { headers: { Authorization: `Bearer ${saved}` } });
      } else {
        const created = await api<Conversation & { token: string }>("/sessions", { method: "POST" });
        saved = created.token;
        localStorage.setItem(SESSION_KEY, saved);
        current = created;
      }
      setToken(saved);
      setSession(current);
      setComplaints(await api<Complaint[]>("/complaints", { headers: { Authorization: `Bearer ${saved}` } }));
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    if (!initialized.current) {
      initialized.current = true;
      void initialize();
    }
  }, [initialize]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [session?.history.length]);

  async function send(value = text) {
    const message = value.trim();
    if (!message || !token || lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    if (pendingRequest.current?.text !== message) {
      pendingRequest.current = { text: message, id: crypto.randomUUID() };
    }
    try {
      const response = await api<ChatResponse>("/chat", {
        method: "POST", headers: { Authorization: `Bearer ${token}` },
        body: JSON.stringify({ text: message, request_id: pendingRequest.current.id }),
      });
      setSession(response);
      setText("");
      pendingRequest.current = null;
      if (response.registration) {
        setRegistration(response.registration);
        setReference(response.registration.reference);
        setAccessCode(response.registration.access_code);
      }
      if (autoRead) void speak(response.reply);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      lock.current = false;
      setBusy(false);
      inputRef.current?.focus();
    }
  }

  async function reset() {
    if (lock.current || !token) return;
    const hasConversation = (session?.history.length ?? 0) > 1 || text.trim().length > 0;
    if (hasConversation && !window.confirm("புதிய உரையாடலைத் தொடங்கலாமா? தற்போதைய உரையாடலும் வரைவும்தான் நீக்கப்படும். பதிவு செய்த புகார்கள் பாதுகாக்கப்படும். Save your reference and access code first. Start a fresh conversation?")) return;
    lock.current = true;
    setBusy(true);
    setError("");
    stopSpeech();
    setVoiceWarning("");
    try {
      const response = await api<Conversation>("/reset", { method: "POST", headers: { Authorization: `Bearer ${token}` } });
      setSession(response);
      setRegistration(null);
      setReference("");
      setAccessCode("");
      setTracked(null);
      pendingRequest.current = null;
      setText("");
      setTab("talk");
      requestAnimationFrame(() => {
        document.getElementById("conversation")?.scrollIntoView({ block: "start" });
        inputRef.current?.focus({ preventScroll: true });
      });
      if (autoRead) void speak(response.history[response.history.length - 1].text);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  async function openTracking() {
    setTab("track");
    setError("");
    try {
      setComplaints(await api<Complaint[]>("/complaints", { headers: { Authorization: `Bearer ${token}` } }));
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  async function track(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setTracked(null);
    try {
      const result = await api<Complaint>("/track", {
        method: "POST", body: JSON.stringify({ reference, access_code: accessCode }),
      });
      setTracked(result);
      setComplaints((items) => items.map((item) => item.reference === result.reference ? result : item));
      if (autoRead) void speak(`${result.reference}. ${result.status_tamil}`);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  const stage = session?.state.stage ?? "category";
  const quickReplies = stage === "category" ? config?.categories
    : stage === "locality" ? config?.localities
    : stage === "urgency" ? { normal: "சாதாரணம்", urgent: "அவசரம்" }
    : stage === "review" ? { "ஆம்": "ஆம், பதிவு செய்", "இல்லை": "இல்லை, திருத்து" }
    : stage === "complete" ? { status: "புகாரின் நிலை" }
    : stage === "landmark" ? { "தெரியவில்லை": "தெரியவில்லை" }
    : stage === "duration" ? { "ஒரு நாள்": "ஒரு நாள்", "மூன்று நாட்கள்": "மூன்று நாட்கள்", "தெரியவில்லை": "தெரியவில்லை" }
    : undefined;

  return (
    <main className="shell">
      <a className="skip" href="#conversation">உள்ளடக்கத்திற்குச் செல்</a>
      <header className="header">
        <div className="brand"><span className="brand-mark" aria-hidden="true">ந</span><div><h1>Namma<span>Voice</span></h1><p>நம்ம ஊர். நம்ம குரல்.</p></div></div>
        <div className="header-meta"><span className="location-tag"><Icon name="track" /> சென்னை / Chennai</span><span className="pill">LOCAL DEMO</span></div>
      </header>
      <div className="demo-notice"><strong>செயல்விளக்கம் மட்டும்</strong> · இது அரசு புகார் தளம் அல்ல. No complaint is sent to government authorities. ஆபத்து / Emergency: <a href="tel:112">112</a>.</div>
      <section className="intro">
        <div className="intro-copy">
          <p className="eyebrow"><span className="eyebrow-line" /> உங்கள் குரல், உங்கள் மாற்றம்</p>
          <h2>பேசுங்கள்.<br /><span>நாங்கள் வழிகாட்டுகிறோம்.</span></h2>
          <p>உங்கள் பகுதியின் பிரச்சினையைத் தமிழில் தெரிவிக்கலாம்.<br />எளிய படிகள். தெளிவான விவரங்கள். உங்கள் உறுதிப்படுத்தல்.</p>
          <a className="hero-cta" href="#conversation" onClick={() => setTab("talk")}>பேசத் தொடங்கலாம் <Icon name="arrow" /></a>
          <div className="hero-assurance"><Icon name="shield" /><span>பெயர், Aadhaar, தொலைபேசி எண் தேவையில்லை.</span></div>
        </div>
        <div className="intro-art" aria-hidden="true">
          <span className="art-label">A LITTLE VOICE. A LOCAL CHANGE.</span>
          <div className="voice-orbit"><div className="orbit-inner"><Icon name="mic" /></div></div>
          <div className="art-greeting"><span className="greeting-dot" /><div><strong>வணக்கம்!</strong><span>தமிழில் பேசலாம்.</span></div><div className="sound-bars">{[12, 24, 16, 32, 20].map((height, index) => <i key={index} style={{ height }} />)}</div></div>
          <svg className="city-line" viewBox="0 0 420 75" fill="none" stroke="currentColor" strokeWidth="1.5"><path d="M0 72h26V40h24v32h15V21h26v51h18V44h20v28h15V32h9V18h8v14h9v40h23V51h25v21h20V29h32v43h18V10h8v12h17v50h20V40h26v32h19V22h27v50h36" /><path d="M72 30h12m-12 9h12m-12 9h12m160-10h18m-18 10h18m-18 10h18M34 49h8m-8 9h8m286-9h10m-10 9h10M367 32h12m-12 10h12m-12 10h12" /></svg>
          <span className="art-caption">நம்ம ஊர். நம்ம குரல்.</span>
        </div>
      </section>
      <div className="workspace-heading"><div><p className="eyebrow">YOUR NEIGHBOURHOOD. YOUR VOICE.</p><h2>நம்ம உதவி மையம்</h2></div><div className="heading-actions"><span className="service-note"><span className="live-dot" /> தமிழில் வழிகாட்டுதல்</span><button className="new-conversation" disabled={!session || busy} onClick={() => void reset()}><Icon name="plus" /><span>புதிய புகார்<small>New conversation</small></span></button></div></div>
      <nav className="tabs" aria-label="முதன்மை வழிசெலுத்தல்">
        <button className={tab === "talk" ? "active" : ""} onClick={() => setTab("talk")} aria-pressed={tab === "talk"}><Icon name="mic" />புகார் தெரிவிக்க</button>
        <button className={tab === "track" ? "active" : ""} onClick={() => void openTracking()} aria-pressed={tab === "track"} disabled={!token}><Icon name="track" />புகாரைக் கண்காணிக்க</button>
      </nav>
      {voiceWarning && <p role="status" className="voice-warning">{voiceWarning}</p>}
      {error && <div role="alert" className="error">{error}
        {!session && <div className="actions"><button onClick={() => void initialize()} disabled={busy}>மீண்டும் முயற்சி</button><button onClick={() => {
          if (window.confirm("Clear the saved session? Save your complaint references and access codes first.")) {
            localStorage.removeItem(SESSION_KEY); void initialize();
          }
        }}>புதிய அமர்வு</button></div>}
      </div>}
      {tab === "talk" ? <div className="workspace">
        <section className="card conversation" id="conversation" aria-label="உரையாடல்">
          <div className="card-heading"><div className="assistant-identity"><span className="assistant-avatar"><Icon name="mic" /></span><div><h3>நம்ம உதவியாளர்</h3><span className="assistant-caption">உங்களுக்காக, படிப்படியாக.</span></div></div><span className="language-badge">தமிழ் / Tanglish</span></div>
          <div className="progress-label"><span>{stageNames[stage]}</span><span>படி {Math.min(steps.indexOf(stage) + 1, 8)} / 8</span></div>
          <progress value={steps.indexOf(stage) + 1} max={8} aria-label="புகார் பதிவு முன்னேற்றம்" />
          <div className="messages" role="log" aria-live="polite" aria-relevant="additions text" aria-busy={busy}>
            {!session && <p>உரையாடல் தயாராகிறது…</p>}
            {session?.history.map((item, index) => <div key={index} className={`message ${item.role}`}>
              <span className="speaker">{item.role === "assistant" ? "நம்மVoice" : "நீங்கள்"}</span><p>{item.text}</p>
            </div>)}
            <div ref={bottomRef} />
          </div>
          {registration && <div className="success" role="status"><strong>பதிவு செய்யப்பட்டது — Demo only</strong><p>குறிப்பு: <b>{registration.reference}</b></p><p>அணுகல் குறியீடு: <b>{registration.access_code}</b></p><small>வேறு சாதனத்தில் கண்காணிக்க இரண்டையும் சேமிக்கவும். Keep both private.</small></div>}
          {quickReplies && <div className={`quick-replies ${stage === "category" ? "category-replies" : ""}`} aria-label="விரைவு பதில்கள்">{Object.entries(quickReplies).map(([key, label]) => <button key={key} disabled={busy || !session} onClick={() => void send(key)}>{stage === "category" && <span className={`category-icon category-${key}`}><Icon name={key} /></span>}{label}</button>)}</div>}
          <form className="composer" onSubmit={(event) => { event.preventDefault(); void send(); }}>
            <label htmlFor="citizen-message">உங்கள் பதில் · Wispr மூலம் பேசவும் அல்லது தட்டச்சு செய்யவும்</label>
            <textarea id="citizen-message" ref={inputRef} value={text} onChange={(event) => setText(event.target.value)} rows={3} maxLength={1000} placeholder="இங்கே கிளிக் செய்து Wispr shortcut-ஐ அழுத்திப் பேசுங்கள்…" disabled={busy || !session} />
            <div className="composer-actions"><button type="button" className="mic-button" disabled={busy || !session} onClick={() => inputRef.current?.focus()} aria-describedby="wispr-help"><span className="mic-icon"><Icon name="mic" /></span><span>Wispr உள்ளீடு<small>கிளிக் செய்து, shortcut மூலம் பேசவும்</small></span></button><button type="submit" className="primary" disabled={busy || !text.trim()}>{busy ? "காத்திருக்கவும்…" : stage === "review" ? "பதிலை அனுப்பு →" : "அனுப்பு →"}</button></div>
            <p id="wispr-help" className="help">இந்தப் பொத்தான் உள்ளீட்டைத் தேர்ந்தெடுக்கும்; ஒலிப்பதிவு செய்யாது. Activate Wispr Pro using your configured desktop shortcut, dictate, review the text, then send.</p>
          </form>
          <div className="voice-controls" aria-busy={speechLoading}>
            <button className={speaking ? "is-speaking" : ""} disabled={!session} onClick={() => void speak(session?.history[session.history.length - 1]?.text ?? "")}><Icon name="volume" />பதிலைக் கேள்</button>
            <button disabled={!speaking && !speechLoading} onClick={stopSpeech}><Icon name="stop" />நிறுத்து</button>
            <label><input type="checkbox" disabled={!session} checked={autoRead} onChange={(event) => {
              setAutoRead(event.target.checked);
              if (event.target.checked && session) void speak(session.history[session.history.length - 1].text);
              else stopSpeech();
            }} /> தானாக வாசி</label>
          </div>
          <p role="status" className="help">{speechLoading ? "தமிழ் குரல் தயாராகிறது… முதல் முறை சிறிது நேரம் ஆகலாம்." : speaking ? "பதில் வாசிக்கப்படுகிறது…" : "தமிழ் குரல் · Local neural TTS (MMS) · இணைய TTS சேவை தேவையில்லை"}</p>
        </section>
        <aside className="sidebar">
          <section className="card guide"><div className="guide-top"><span className="guide-icon"><Icon name="mic" /></span><p className="eyebrow">WISPR FLOW PRO</p></div><h3>பேசத் தயாரா?</h3><ol><li>Wispr desktop app-ஐத் திறக்கவும்.</li><li>மொழியை <strong>Tamil</strong> என அமைக்கவும்.</li><li>பதில் பெட்டியில் கிளிக் செய்யவும்.</li><li>உங்கள் Wispr shortcut மூலம் பேசவும்.</li><li>உரையைச் சரிபார்த்து அனுப்பவும்.</li></ol><p className="help">Wispr Pro is an external dictation tool, not an embedded voice API. Speech is processed under Wispr&apos;s account/privacy settings.</p></section>
          <section className="card draft-card"><div className="side-heading"><Icon name="draft" /><h3>உங்கள் புகார் வரைவு</h3></div><dl className="draft">
            {Object.entries(session?.state.draft ?? {}).map(([key, value]) => <div key={key}><dt>{stageNames[key] ?? key}</dt><dd>{key === "category" ? config?.categories[value] : key === "locality" ? config?.localities[value] : key === "urgency" ? value === "urgent" ? "அவசரம்" : "சாதாரணம்" : value}</dd></div>)}
          </dl>{!Object.keys(session?.state.draft ?? {}).length && <p className="muted">உங்கள் பதில்கள் இங்கே தோன்றும்.</p>}<button className="outline full" disabled={!session || busy} onClick={() => void reset()}>புதிய புகாரைத் தொடங்கு</button></section>
          <section className="privacy"><div className="side-heading"><Icon name="shield" /><strong>உங்கள் உறுதி முக்கியம்.</strong></div><p>நீங்கள் &quot;ஆம்&quot; என்று உறுதி செய்யும் வரை புகார் பதிவு செய்யப்படாது. பெயர், Aadhaar, தொலைபேசி எண் தேவையில்லை.</p><p>உரையாடலும் புகாரும் இந்த லேப்டாப்பின் தரவுத்தளத்தில் சேமிக்கப்படும். Speech output is generated locally; Wispr dictation uses Wispr&apos;s service.</p></section>
        </aside>
      </div> : <section id="conversation" className="card tracking">
        <p className="eyebrow">COMPLAINT TRACKING</p><h3>உங்கள் புகாரின் நிலை</h3><p>வேறு சாதனத்தில் பதிவு செய்திருந்தால் குறிப்பு எண் மற்றும் தனிப்பட்ட அணுகல் குறியீடு தேவை.</p>
        <form onSubmit={(event) => void track(event)} className="tracking-form">
          <label>குறிப்பு எண்<input required value={reference} onChange={(event) => setReference(event.target.value)} placeholder="NV-YYYYMMDD-XXXXXXXXXXXX" /></label>
          <label>அணுகல் குறியீடு<input required type="password" autoComplete="off" value={accessCode} onChange={(event) => setAccessCode(event.target.value)} /></label>
          <button className="primary" disabled={busy}>நிலையைப் பார்</button>
        </form>
        {tracked && <ComplaintCard complaint={tracked} config={config} onSpeak={() => void speak(`${tracked.reference}. ${tracked.status_tamil}`)} />}
        <h3>இந்தச் சாதனத்தில் பதிவு செய்தவை</h3>
        {complaints.length === 0 && <p>இதுவரை புகார்கள் இல்லை.</p>}
        {complaints.map((item) => <ComplaintCard key={item.reference} complaint={item} config={config} onSpeak={() => void speak(`${item.reference}. ${item.status_tamil}`)} />)}
      </section>}
      <footer><div className="footer-brand"><span className="footer-mark" aria-hidden="true">ந</span><span><strong>NammaVoice</strong><small>Chennai civic services demo · No LLM</small></span></div><Link href="/staff">பணியாளர் / Staff dashboard →</Link></footer>
    </main>
  );
}

function ComplaintCard({ complaint, config, onSpeak }: { complaint: Complaint; config: Config | null; onSpeak: () => void }) {
  return <article className="complaint-card"><div className="card-heading"><strong>{complaint.reference}</strong><span className="status">{complaint.status_tamil}</span></div><h4>{config?.categories[complaint.details.category ?? ""]}</h4><p>{config?.localities[complaint.details.locality ?? ""]} · {complaint.details.street}</p><p className="help">{complaint.department} · Indicative demo routing</p><button onClick={onSpeak}>நிலையைக் கேள்</button><details><summary>நிலை வரலாறு</summary><ul>{complaint.audit.map((entry, index) => <li key={index}>{new Date(entry.at).toLocaleString()} — {config?.statuses[entry.status]}: {entry.note}</li>)}</ul></details></article>;
}
