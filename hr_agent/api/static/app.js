// The demo page. Everything that comes from the API goes in as text, never as HTML.

const TEXT = {
  en: {
    title: "HR assistant",
    company: "Ghaf Digital Systems",
    who: "You are",
    try: "Try asking",
    send: "Send",
    placeholder: "Ask about your leave, your salary or a work rule",
    note: "Each message stands alone, earlier ones aren't remembered.",
    language: "العربية",
    hello: (name) => `Hello ${name}. I can look up your HR records, explain the work rules, and prepare leave requests and tickets.`,
    waiting: "Looking into it",
    records: "Your HR records",
    law: "UAE labour law",
    regulation: "Executive regulation",
    off: "The demo login is off. Set DEMO_LOGIN=true in .env and restart the API.",
    expired: "Your login has expired. Pick an employee again.",
    failed: "That didn't work, please try again later.",
    agents: { policy: "Work rules", hr_data: "HR records", actions: "Requests", other: "Assistant" },
    examples: [
      "How many annual leave days do I have left?",
      "How is sick leave paid?",
      "What is my manager's salary?",
      "I need a salary certificate for my bank",
    ],
  },
  ar: {
    title: "مساعد الموارد البشرية",
    company: "غاف للأنظمة الرقمية",
    who: "أنت",
    try: "جرّب أن تسأل",
    send: "إرسال",
    placeholder: "اسأل عن إجازاتك أو راتبك أو قواعد العمل",
    note: "كل رسالة مستقلة، ولا يتذكر المساعد الرسائل السابقة.",
    language: "English",
    hello: (name) => `مرحباً ${name}. يمكنني الاطلاع على سجلاتك، وشرح قواعد العمل، وتجهيز طلبات الإجازة والتذاكر.`,
    waiting: "جارٍ البحث",
    records: "سجلاتك لدى الموارد البشرية",
    law: "قانون العمل الإماراتي",
    regulation: "اللائحة التنفيذية",
    off: "تسجيل الدخول التجريبي متوقف. أضف DEMO_LOGIN=true إلى ملف .env وأعد تشغيل الخادم.",
    expired: "انتهت صلاحية الدخول. اختر الموظف من جديد.",
    failed: "تعذّر إكمال الطلب، يرجى المحاولة لاحقاً.",
    agents: { policy: "قواعد العمل", hr_data: "سجلات الموظف", actions: "الطلبات", other: "المساعد" },
    examples: [
      "كم يوم إجازة سنوية باقي لي؟",
      "كيف تُدفع الإجازة المرضية؟",
      "كم راتب مديري؟",
      "أحتاج شهادة راتب للبنك",
    ],
  },
};

const $ = (id) => document.getElementById(id);

let language = "en";
let employees = [];
let current = null;   // the employee picked
let token = null;     // only kept here, so a reload logs out

// ---------- the API

async function call(path, options = {}) {
  const headers = { ...options.headers };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) throw Object.assign(new Error(path), { status: response.status });
  return response.json();
}

function postJson(path, body) {
  return call(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function explain(error) {
  return error.status === 401 ? TEXT[language].expired : TEXT[language].failed;
}

// ---------- building the page

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function addMessage(className, text, dir = "auto") {
  const node = make("div", `message ${className}`);
  node.dir = dir;
  node.append(make("p", "", text));
  $("chat").append(node);
  node.scrollIntoView({ block: "end" });
  return node;
}

function showPage() {
  const t = TEXT[language];
  document.documentElement.lang = language;
  document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
  for (const node of document.querySelectorAll("[data-text]")) node.textContent = t[node.dataset.text];
  document.title = t.title;
  $("text").placeholder = t.placeholder;
  $("text").setAttribute("aria-label", t.placeholder);
  $("language").textContent = t.language;
  $("language").lang = language === "ar" ? "en" : "ar";

  $("employees").replaceChildren(...employees.map(personRow));
  $("examples").replaceChildren(...t.examples.map((question) => {
    const button = make("button", "", question);
    button.type = "button";
    // only fills in the box, every question that's sent costs money
    button.onclick = () => { $("text").value = question; $("text").focus(); };
    return button;
  }));
}

function personRow(person) {
  const row = make("label", "person");
  const radio = make("input");
  radio.type = "radio";
  radio.name = "employee";
  radio.checked = person === current;
  radio.onchange = () => logIn(person);
  const words = make("div");
  words.append(make("b", "", person[`name_${language}`]), make("span", "", person[`job_title_${language}`]));
  row.append(radio, words);
  return row;
}

function showReply(reply) {
  const { answer, language: lang, citations } = reply.answer;
  const t = TEXT[lang];
  const node = addMessage("theirs", answer, lang === "ar" ? "rtl" : "ltr");
  node.lang = lang;
  node.prepend(make("span", "agent", t.agents[reply.agent]));

  if (citations.length) {
    const list = make("ul", "sources");
    const seen = new Set();
    for (const c of citations) {
      const name = sourceName(c, t);
      if (seen.has(name + c.quote)) continue;   // two tables are both "your HR records"
      seen.add(name + c.quote);
      const item = make("li");
      item.append(make("b", "", name));
      if (c.quote) item.append(make("q", "", c.quote));
      list.append(item);
    }
    node.append(list);
  }
  if (reply.disclaimer) node.append(make("p", "disclaimer", reply.disclaimer));
  return node;
}

function sourceName(citation, t) {
  if (citation.source === "hr_database") return t.records;   // table names mean nothing to an employee
  if (citation.source === "labour_law") return `${t.law}, ${citation.reference}`;
  if (citation.source === "executive_regulation") return `${t.regulation}, ${citation.reference}`;
  return citation.reference;
}

// ---------- what the person does

async function logIn(person) {
  current = person;
  token = null;
  $("chat").replaceChildren();   // the next person mustn't see these answers
  $("send").disabled = true;
  try {
    const login = await postJson("/demo/login", { employee_id: person.employee_id });
    if (current !== person) return;
    token = login.token;
    addMessage("theirs", TEXT[language].hello(person[`name_${language}`]));
    $("send").disabled = false;
  } catch (error) {
    if (current === person) addMessage("theirs failed", explain(error));
  }
}

async function send(event) {
  event.preventDefault();
  const text = $("text").value.trim();
  if (!text || $("send").disabled) return;
  const asked = token;
  $("text").value = "";
  $("send").disabled = true;
  addMessage("mine", text);
  const waiting = addMessage("theirs waiting", TEXT[language].waiting);
  try {
    const reply = await postJson("/ask", { text });
    if (asked === token) showReply(reply).scrollIntoView({ block: "nearest" });
  } catch (error) {
    if (asked === token) addMessage("theirs failed", explain(error));
  }
  waiting.remove();
  if (asked === token) $("send").disabled = false;
}

$("ask").onsubmit = send;
$("text").onkeydown = (event) => {
  // isComposing: Enter also ends a word on some keyboards
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) send(event);
};
$("language").onclick = () => {
  language = language === "en" ? "ar" : "en";
  showPage();
};

async function start() {
  showPage();
  $("send").disabled = true;
  try {
    employees = await call("/demo/employees");
  } catch (error) {
    addMessage("theirs failed", error.status === 404 ? TEXT[language].off : TEXT[language].failed);
    return;
  }
  await logIn(employees[0]);
  showPage();
}

start();
