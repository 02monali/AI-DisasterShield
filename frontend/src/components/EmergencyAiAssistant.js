import { useEffect, useRef, useState } from "react";
import { useAuth } from "@clerk/react";
import { Bot, Send, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { API, apiRequest, messageFromError } from "../lib/api";

const quickPrompts = {
  en: ["How should I prepare for a flash flood?", "What are early landslide warning signs?"],
  hi: ["बाढ़ आने पर तुरंत क्या करना चाहिए?", "भूस्खलन के संकेत क्या हैं?"],
  mr: ["अचानक पूर आल्यास काय करावे?", "दरड कोसळण्याची चिन्हे कोणती?"],
};

export const EmergencyAiAssistant = () => {
  const { getToken } = useAuth();
  const [language, setLanguage] = useState("en");
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);
  const [historyError, setHistoryError] = useState(false);
  const conversation = useRef(localStorage.getItem("disastershield-conversation-id") || globalThis.crypto?.randomUUID?.() || String(Date.now()));
  const mounted = useRef(true);
  const activeRequest = useRef(null);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; activeRequest.current?.abort(); };
  }, []);

  useEffect(() => {
    let cancelled = false;
    localStorage.setItem("disastershield-conversation-id", conversation.current);
    apiRequest(getToken, "get", "/assistant/history?limit=12").then(({ data }) => {
      if (cancelled) return;
      setMessages(data);
      const latestConversation = [...data].reverse().find((message) => message.conversation_id)?.conversation_id;
      if (latestConversation) { conversation.current = latestConversation; localStorage.setItem("disastershield-conversation-id", latestConversation); }
      setHistoryError(false);
    }).catch(() => { if (!cancelled) setHistoryError(true); });
    return () => { cancelled = true; };
  }, [getToken]);

  const send = async (text = input) => {
    const value = text.trim();
    if (!value || loading) return;
    const userMessage = { id: `u-${Date.now()}`, role: "user", content: value };
    const assistantId = `a-${Date.now()}`;
    setMessages((current) => [...current, userMessage, { id: assistantId, role: "assistant", content: "" }]);
    setInput(""); setLoading(true);
    const controller = new AbortController();
    activeRequest.current = controller;
    try {
      const token = await getToken();
      const response = await fetch(`${API}/assistant/chat`, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify({ message: value, language, conversation_id: conversation.current }), signal: controller.signal });
      if (!response.ok) throw new Error("The guidance service could not start.");
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { value: chunk, done } = await reader.read();
        if (done) break;
        if (!mounted.current) return;
        buffer += decoder.decode(chunk, { stream: true });
        const events = buffer.split("\n\n");
        buffer = events.pop();
        events.forEach((event) => {
          const line = event.split("\n").find((item) => item.startsWith("data: "));
          if (!line) return;
          const data = JSON.parse(line.slice(6));
          if (data.error) throw new Error(data.error);
          if (data.delta && mounted.current) setMessages((current) => current.map((item) => item.id === assistantId ? { ...item, content: item.content + data.delta } : item));
        });
      }
    } catch (error) {
      if (error.name === "AbortError") return;
      toast.error(messageFromError(error));
      if (mounted.current) setMessages((current) => current.map((item) => item.id === assistantId ? { ...item, content: "Guidance is temporarily unavailable. Please follow verified local authority information." } : item));
    } finally { if (activeRequest.current === controller) activeRequest.current = null; if (mounted.current) setLoading(false); }
  };

  return (
    <section className="assistant-panel" data-testid="emergency-ai-assistant">
      <div className="section-heading"><div><span className="eyebrow"><Sparkles size={13} /> GPT 5.6 TERRA</span><h2>Emergency Safety Assistant</h2></div><div className="language-tabs">{[["en", "EN"], ["hi", "हिंदी"], ["mr", "मराठी"]].map(([code, label]) => <button data-testid={`assistant-language-${code}`} className={language === code ? "active" : ""} key={code} onClick={() => setLanguage(code)}>{label}</button>)}</div></div>
      <div className="quick-prompts">{quickPrompts[language].map((prompt, index) => <button data-testid={`assistant-quick-prompt-${language}-${index}`} key={prompt} onClick={() => send(prompt)}>{prompt}</button>)}</div>
      {historyError && <div className="inline-warning" data-testid="assistant-history-warning">Previous guidance history could not be loaded. You can still ask a new question.</div>}
      <div className="chat-stream" data-testid="emergency-ai-response-container">
        {messages.length === 0 && <div className="chat-empty" data-testid="assistant-empty-state"><Bot size={28} /><span>Ask for preparedness checklists or flood and landslide safety guidance.</span></div>}
        {messages.map((message, index) => <div data-testid={`assistant-message-${index}`} key={message.id || index} className={`chat-message ${message.role}`}><span>{message.role === "assistant" ? "Shield AI" : "You"}</span><p>{message.content || <i className="typing">•••</i>}</p></div>)}
      </div>
      <div className="chat-input"><input data-testid="emergency-ai-chat-input" value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => e.key === "Enter" && send()} placeholder="Ask a safety question…" /><button data-testid="emergency-ai-chat-send-btn" onClick={() => send()} disabled={loading || !input.trim()} aria-label="Send"><Send size={18} /></button></div>
      <small className="assistant-disclaimer" data-testid="assistant-disclaimer">Educational safety guidance only — not an official alert, diagnosis or rescue dispatch service.</small>
    </section>
  );
};