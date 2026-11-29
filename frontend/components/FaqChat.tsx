"use client";

import { ArrowLeft, Bot, Send } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { API_URL } from "@/lib/api";

const FAQS = [
  {
    question: "Como faço uma reserva?",
    keywords: ["reservo","reserva", "reservar", "agendar", "agendo"],
    answer: "Escolha o dia e os blocos de horário consecutivos, selecione o arquivo G-code já fatiado para esta máquina e confirme a reserva.",
  },
  {
    question: "Quanto custa e como pago?",
    keywords: ["preco","pago", "custo", "custa", "pagar", "pagamento", "credito", "creditos","valores", "valor"],
    answer: "O preço é exibido em créditos por hora. O total da reserva aparece antes de confirmar; os créditos ficam vinculados à reserva e o pagamento ao fornecedor depende de um recibo válido.",
  },
  {
    question: "Quais arquivos posso enviar?",
    keywords: ["arquivos", "arquivo", "g-code", "gcode", "formato", "formatos","extensao","extensões"],
    answer: "Envie um G-code já fatiado e preparado para a máquina. São aceitas extensões .gcode, .gco, .g, .nc, .ngc e .tap.",
  },
  {
    question: "Como vejo os horários disponíveis?",
    keywords: ["horario", "horarios", "disponibilidade", "disponivel", "livre", "agenda", "agendamento"],
    answer: "Os horários livres aparecem por dia em blocos de 30 minutos. Para reservar mais de um bloco, escolha horários consecutivos.",
  },
  {
    question: "Quais materiais e dimensões a máquina aceita?",
    keywords: ["material", "materiais", "dimensao", "dimensoes", "volume", "bico"],
    answer: "Os materiais, o volume útil e as demais especificações estão na ficha de cada máquina no marketplace.",
  },
  {
    question: "Como funciona a nota fiscal (NFS-e)?",
    keywords: ["nfs-e", "nfse", "nota fiscal", "nota", "fiscal", "cnpj", "erp", "empresa"],
    answer: "Empresas informam o CNPJ em Empresa e ERP e podem exigir a NFS-e. Nesse caso, depois da impressão o fornecedor envia o XML da nota e a plataforma confere CNPJs, valor e código da reserva antes de liberar o pagamento. No marketplace, as máquinas que emitem nota têm a marca \"Emite NFS-e\".",
  },
  {
    question: "O que é o copiloto de engenharia?",
    keywords: ["copiloto", "inteligencia artificial", "assistente", "qual maquina", "qual impressora", "recomenda"],
    answer: "Depois de entrar, descreva a peça em texto, como \"peça de 15 x 8 x 4 cm em PETG em Campinas até sexta\". O copiloto mostra as máquinas publicadas que servem, com o motivo, o primeiro horário livre e o link para reservar.",
  },
];

type ChatMessage = { author: "user" | "bot"; text: string };

const WELCOME_MESSAGE: ChatMessage = {
  author: "bot",
  text: "Olá! Posso ajudar com dúvidas sobre reservas, pagamentos, arquivos e horários.",
};

const FALLBACK = "Ainda não encontrei uma resposta para essa dúvida. Posso ajudar com reservas, preços, arquivos aceitos, horários ou informações das máquinas.";

/** Resposta pronta por palavra-chave: usada quando o assistente (Groq) não responde. */
function localAnswer(text: string) {
  const normalized = normalize(text);
  const faq = FAQS.find(({ question: title, keywords }) =>
    [title, ...keywords].some((term) => normalized.includes(normalize(term))),
  );
  return faq?.answer ?? FALLBACK;
}

/** Pergunta ao assistente da plataforma; null se ele estiver fora do ar ou no limite. */
async function remoteAnswer(question: string, history: ChatMessage[]): Promise<string | null> {
  try {
    const response = await fetch(`${API_URL}/faq`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history: history.slice(1).slice(-6).map((m) => ({ author: m.author, text: m.text.slice(0, 600) })) }),
      signal: AbortSignal.timeout(12_000),
    });
    if (!response.ok) return null;
    return ((await response.json()) as { answer: string }).answer;
  } catch {
    return null;
  }
}

function normalize(text: string) {
  return text.toLocaleLowerCase("pt-BR").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
}

export function FaqChat() {
  const [messages, setMessages] = useState<ChatMessage[]>([WELCOME_MESSAGE]);
  const [question, setQuestion] = useState("");
  const [thinking, setThinking] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);

  // mensagem nova (ou "Pensando…") sempre à vista: rola a conversa até o fim
  useEffect(() => {
    const list = listRef.current;
    if (list && messages.length > 1) list.scrollTo({ top: list.scrollHeight, behavior: "smooth" });
  }, [messages, thinking]);

  function backToOptions() {
    setMessages([WELCOME_MESSAGE]);
    setQuestion("");
  }

  async function ask(text: string) {
    const trimmed = text.trim().slice(0, 300);
    if (!trimmed || thinking) return;
    const history = messages;
    setMessages((current) => [...current, { author: "user", text: trimmed }]);
    setQuestion("");
    setThinking(true);
    const answer = (await remoteAnswer(trimmed, history)) ?? localAnswer(trimmed);
    setMessages((current) => [...current, { author: "bot", text: answer }]);
    setThinking(false);
  }

  return (
    <div className="flex h-[34rem] min-w-0 flex-col overflow-hidden rounded-xl border border-slate-800 bg-slate-900/60">
      <div className="flex items-center gap-2 border-b border-slate-800 px-5 py-3.5 text-sm font-semibold text-white">
        <Bot className="h-4 w-4 text-blue-400" /> Dúvidas frequentes
      </div>
      <div ref={listRef} className="flex flex-1 flex-col gap-3 overflow-y-auto bg-slate-950/30 p-4" aria-live="polite">
        {messages.map((message, index) => (
          <div
            key={`${index}-${message.author}`}
            className={`max-w-[90%] rounded-xl px-3 py-2 text-sm leading-relaxed ${
              message.author === "user"
                ? "self-end bg-blue-700 text-white"
                : "self-start border border-slate-800 bg-slate-950/80 text-slate-200"
            }`}
          >
            {message.text}
          </div>
        ))}
        {thinking && (
          <div className="self-start rounded-xl border border-slate-800 bg-slate-950/80 px-3 py-2 text-sm text-slate-400">Pensando…</div>
        )}
        {messages.length > 1 && !thinking && (
          <button
            type="button"
            onClick={backToOptions}
            className="inline-flex items-center gap-1.5 self-start rounded-lg border border-blue-700/60 px-3 py-1.5 text-xs font-medium text-blue-200 hover:border-blue-500 hover:bg-blue-950"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Voltar às opções
          </button>
        )}
        {messages.length === 1 && (
          <div className="mt-1 flex flex-col items-start gap-2">
            {FAQS.map(({ question: prompt }) => (
              <button
                key={prompt}
                type="button"
                onClick={() => void ask(prompt)}
                className="rounded-full border border-blue-700/60 bg-slate-900 px-3 py-1.5 text-left text-xs text-blue-200 hover:border-blue-500 hover:bg-blue-950"
              >
                {prompt}
              </button>
            ))}
          </div>
        )}
      </div>
      <form
        className="flex gap-2 border-t border-slate-800 bg-slate-900/60 p-3"
        onSubmit={(event) => {
          event.preventDefault();
          void ask(question);
        }}
      >
        <input
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="Digite sua dúvida…"
          maxLength={300}
          aria-label="Digite sua dúvida"
          className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-400 focus:border-blue-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={!question.trim() || thinking}
          aria-label="Enviar dúvida"
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-blue-600 text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-800 disabled:text-slate-500"
        >
          <Send className="h-4 w-4" />
        </button>
      </form>
      <p className="bg-slate-900/60 px-3 pb-2.5 text-[11px] leading-snug text-slate-500">
        Respostas geradas por IA (Groq) a partir das regras da plataforma. Não escreva dados pessoais.
      </p>
    </div>
  );
}
