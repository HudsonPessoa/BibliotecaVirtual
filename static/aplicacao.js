const grid = document.querySelector("#book-grid");
const searchInput = document.querySelector("#search-input");
const statusFilter = document.querySelector("#status-filter");
const resultsLabel = document.querySelector("#results-label");
const emptyState = document.querySelector("#empty-state");
const errorBanner = document.querySelector("#error-banner");
const bookDialog = document.querySelector("#book-dialog");
const bookForm = document.querySelector("#book-form");
const formError = document.querySelector("#form-error");
const confirmDialog = document.querySelector("#confirm-dialog");

let books = [];
let loanRequests = [];
let editingId = null;
let deletingId = null;
const isAdmin = document.body.dataset.role === "admin";
const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
const loanRequestList = document.querySelector("#loan-requests");
const historyToggle = document.querySelector("#toggle-loan-history");
const clearHistoryButton = document.querySelector("#clear-loan-history");
const historyFeedback = document.querySelector("#loan-history-feedback");
const historyPreferenceKey = `loan-history-hidden-${document.body.dataset.userId}`;
let historyHidden = !isAdmin && localStorage.getItem(historyPreferenceKey) === "true";
const historicalStatuses = new Set(["rejected", "returned", "cancelled"]);

const genreClasses = {
  ficção: "cover-fiction",
  fantasia: "cover-fantasy",
  romance: "cover-romance",
  biografia: "cover-biography",
  história: "cover-history",
  tecnologia: "cover-technology",
};

async function request(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const response = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(method !== "GET" ? { "X-CSRF-Token": csrfToken } : {}),
      ...options.headers,
    },
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Não foi possível concluir a operação.");
  return result;
}

async function loadBooks() {
  errorBanner.hidden = true;
  try {
    const loanRequestsPath = isAdmin ? "/api/loan-requests" : "/api/my-loan-requests";
    const [bookResult, loanResult] = await Promise.all([
      request("/api/books"),
      request(loanRequestsPath),
    ]);
    books = bookResult.books;
    loanRequests = loanResult.requests;
    render();
  } catch (error) {
    errorBanner.textContent = error.message;
    errorBanner.hidden = false;
  }
}

function createElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function render() {
  const search = searchInput.value.trim().toLocaleLowerCase("pt-BR");
  const status = statusFilter.value;
  const filtered = books.filter((book) => {
    const matchesSearch = !search || [book.title, book.author, book.genre]
      .some((value) => value.toLocaleLowerCase("pt-BR").includes(search));
    return matchesSearch && (!status || book.status === status);
  });

  document.querySelector("#total-count").textContent = books.length;
  document.querySelector("#available-count").textContent =
    books.filter((book) => book.status === "available").length;
  document.querySelector("#borrowed-count").textContent =
    books.filter((book) => book.status === "borrowed").length;

  resultsLabel.textContent = `${filtered.length} ${filtered.length === 1 ? "livro encontrado" : "livros encontrados"}`;
  grid.replaceChildren(...filtered.map(createBookCard));
  renderLoanRequests();
  emptyState.hidden = filtered.length !== 0;
  if (books.length === 0) {
    document.querySelector("#empty-title").textContent = "Sua estante está esperando";
    document.querySelector("#empty-description").textContent = "Adicione o primeiro livro e comece a montar seu acervo.";
  } else {
    document.querySelector("#empty-title").textContent = "Nenhum livro encontrado";
    document.querySelector("#empty-description").textContent = "Experimente buscar por outro título ou autor.";
  }
}

function createBookCard(book) {
  const card = createElement("article", "book-card");
  const cover = createElement("div", `cover ${genreClasses[book.genre.toLocaleLowerCase("pt-BR")] || "cover-default"}`);
  cover.setAttribute("aria-label", `Capa ilustrativa de ${book.title}`);
  const coverContent = createElement("div", "cover-content");
  coverContent.append(
    createElement("span", "cover-label", book.genre),
    createElement("span", "cover-title", book.title),
    createElement("span", "cover-author", book.author),
  );
  cover.append(coverContent);

  const info = createElement("div", "book-info");
  info.append(
    createElement("span", "genre-badge", book.genre),
    createElement("h3", "book-title", book.title),
    createElement("p", "book-author", book.author),
  );

  const meta = createElement("div", "book-meta");
  meta.append(createElement("span", "", String(book.year)));
  meta.append(createElement(
    "span",
    `availability${book.status === "borrowed" ? " borrowed" : ""}`,
    book.status === "available" ? "Disponível" : "Em leitura",
  ));
  if (isAdmin) {
    const actions = createElement("div", "card-actions");
    const editButton = createElement("button", "icon-button", "✎");
    editButton.type = "button";
    editButton.setAttribute("aria-label", `Editar ${book.title}`);
    editButton.addEventListener("click", () => openEditDialog(book));
    const deleteButton = createElement("button", "icon-button delete-book", "×");
    deleteButton.type = "button";
    deleteButton.setAttribute("aria-label", `Remover ${book.title}`);
    deleteButton.addEventListener("click", () => openDeleteDialog(book));
    actions.append(editButton, deleteButton);
    meta.append(actions);
  } else {
    const loanAction = createElement("div", "loan-book-action");
    const activeRequest = loanRequests.find(
      (loanRequest) =>
        loanRequest.book_id === book.id &&
        ["pending", "approved"].includes(loanRequest.status),
    );
    if (activeRequest) {
      loanAction.append(createElement(
        "span",
        "loan-state",
        activeRequest.status === "pending" ? "Aguardando aprovação" : "Emprestado para você",
      ));
    } else if (book.loan_pending) {
      loanAction.append(createElement("span", "loan-state", "Solicitado por outro leitor"));
    } else if (book.status === "available") {
      const requestButton = createElement("button", "loan-button", "Solicitar empréstimo");
      requestButton.type = "button";
      requestButton.addEventListener("click", () => submitLoanRequest(book, requestButton));
      loanAction.append(requestButton);
    } else {
      loanAction.append(createElement("span", "loan-state", "Indisponível"));
    }
    info.append(meta, loanAction);
    card.append(cover, info);
    return card;
  }
  info.append(meta);
  card.append(cover, info);
  return card;
}

function renderLoanRequests() {
  const hasHistory = loanRequests.some((item) => historicalStatuses.has(item.status));
  if (historyToggle) historyToggle.disabled = !hasHistory;
  if (clearHistoryButton) clearHistoryButton.disabled = !hasHistory;
  if (historyToggle) {
    historyToggle.textContent = historyHidden ? "Mostrar histórico" : "Ocultar histórico";
    historyToggle.setAttribute("aria-expanded", String(!historyHidden));
  }

  const requests = isAdmin
    ? loanRequests
    : loanRequests
      .filter((item) => !historyHidden || !historicalStatuses.has(item.status))
      .slice()
      .sort((left, right) => right.id - left.id);
  if (requests.length === 0) {
    const emptyMessage = isAdmin
      ? "Ainda não há solicitações de empréstimo."
      : loanRequests.length > 0 && historyHidden
        ? "Histórico oculto. Use “Mostrar histórico” para exibi-lo."
        : "Você ainda não solicitou nenhum livro.";
    loanRequestList.replaceChildren(createElement("p", "loan-empty", emptyMessage));
    return;
  }

  loanRequestList.replaceChildren(...requests.map(createLoanRequestCard));
}

function createLoanRequestCard(loanRequest) {
  const card = createElement("article", "loan-request-card");
  const details = createElement("div", "loan-request-details");
  details.append(
    createElement("h3", "loan-request-title", loanRequest.book_title),
    createElement(
      "p",
      "loan-request-meta",
      isAdmin
        ? `${loanRequest.user_name} · ${loanRequest.user_email}`
        : loanRequest.book_author,
    ),
  );
  const statusLabels = {
    pending: "Pendente",
    approved: "Emprestado",
    rejected: "Recusada",
    returned: "Devolvido",
    cancelled: "Cancelada",
  };
  const status = createElement(
    "span",
    `loan-request-status ${loanRequest.status}`,
    statusLabels[loanRequest.status],
  );
  card.append(details, status);

  if (isAdmin && loanRequest.status === "pending") {
    const actions = createElement("div", "loan-request-actions");
    actions.append(
      createLoanDecisionButton(loanRequest, "approved", "Aprovar", "primary-button"),
      createLoanDecisionButton(loanRequest, "rejected", "Recusar", "secondary-button"),
    );
    card.append(actions);
  } else if (!isAdmin && loanRequest.status === "pending") {
    card.append(
      createLoanDecisionButton(
        loanRequest,
        "cancelled",
        "Cancelar solicitação",
        "secondary-button",
      ),
    );
  } else if (isAdmin && loanRequest.status === "approved") {
    card.append(
      createLoanDecisionButton(loanRequest, "returned", "Registrar devolução", "secondary-button"),
    );
  } else if (!isAdmin && loanRequest.status === "approved") {
    card.append(
      createLoanDecisionButton(loanRequest, "returned", "Devolver livro", "secondary-button"),
    );
  }
  return card;
}

function createLoanDecisionButton(loanRequest, status, label, className) {
  const button = createElement("button", className, label);
  button.type = "button";
  button.addEventListener("click", () => updateLoanRequest(loanRequest.id, status, button));
  return button;
}

historyToggle?.addEventListener("click", () => {
  historyHidden = !historyHidden;
  localStorage.setItem(historyPreferenceKey, String(historyHidden));
  renderLoanRequests();
});

clearHistoryButton?.addEventListener("click", clearLoanHistory);

async function clearLoanHistory() {
  if (!window.confirm("Apagar o histórico de empréstimos já finalizados? Essa ação não pode ser desfeita.")) {
    return;
  }
  clearHistoryButton.disabled = true;
  try {
    const result = await request("/api/my-loan-requests/history", { method: "DELETE" });
    historyFeedback.textContent = result.deleted
      ? `Histórico apagado (${result.deleted} registro(s)).`
      : "Não há histórico finalizado para apagar.";
    historyFeedback.hidden = false;
    await loadBooks();
  } catch (error) {
    errorBanner.textContent = error.message;
    errorBanner.hidden = false;
    clearHistoryButton.disabled = false;
  }
}

async function submitLoanRequest(book, button) {
  button.disabled = true;
  try {
    await request(`/api/books/${book.id}/loan-requests`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    await loadBooks();
  } catch (error) {
    errorBanner.textContent = error.message;
    errorBanner.hidden = false;
  } finally {
    button.disabled = false;
  }
}

async function updateLoanRequest(requestId, status, button) {
  button.disabled = true;
  try {
    await request(`/api/loan-requests/${requestId}`, {
      method: "PUT",
      body: JSON.stringify({ status }),
    });
    await loadBooks();
  } catch (error) {
    errorBanner.textContent = error.message;
    errorBanner.hidden = false;
    button.disabled = false;
  }
}

function openCreateDialog() {
  editingId = null;
  bookForm.reset();
  formError.hidden = true;
  document.querySelector("#dialog-title").textContent = "Adicionar livro";
  document.querySelector("#save-book-button").textContent = "Salvar livro";
  bookDialog.showModal();
  bookForm.elements.title.focus();
}

function openEditDialog(book) {
  editingId = book.id;
  bookForm.reset();
  formError.hidden = true;
  document.querySelector("#dialog-title").textContent = "Editar livro";
  document.querySelector("#save-book-button").textContent = "Salvar alterações";
  for (const [field, value] of Object.entries(book)) {
    if (bookForm.elements[field]) bookForm.elements[field].value = value ?? "";
  }
  bookDialog.showModal();
  bookForm.elements.title.focus();
}

function openDeleteDialog(book) {
  deletingId = book.id;
  document.querySelector("#confirm-description").textContent =
    `“${book.title}” será removido permanentemente do acervo.`;
  confirmDialog.showModal();
}

document.querySelector("#add-book-button")?.addEventListener("click", openCreateDialog);
document.querySelectorAll(".close-dialog").forEach((button) => {
  button.addEventListener("click", () => bookDialog.close());
});
document.querySelector("#clear-filters-button").addEventListener("click", () => {
  searchInput.value = "";
  statusFilter.value = "";
  render();
});
searchInput.addEventListener("input", render);
statusFilter.addEventListener("change", render);

document.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    searchInput.focus();
  }
});

bookForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  formError.hidden = true;
  const formData = new FormData(bookForm);
  const payload = Object.fromEntries(formData.entries());
  payload.year = Number(payload.year);
  const path = editingId === null ? "/api/books" : `/api/books/${editingId}`;
  const method = editingId === null ? "POST" : "PUT";
  const saveButton = document.querySelector("#save-book-button");
  saveButton.disabled = true;
  try {
    await request(path, { method, body: JSON.stringify(payload) });
    bookDialog.close();
    await loadBooks();
  } catch (error) {
    formError.textContent = error.message;
    formError.hidden = false;
  } finally {
    saveButton.disabled = false;
  }
});

document.querySelector("#confirm-delete-button").addEventListener("click", async (event) => {
  event.preventDefault();
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await request(`/api/books/${deletingId}`, { method: "DELETE" });
    confirmDialog.close();
    await loadBooks();
  } catch (error) {
    confirmDialog.close();
    errorBanner.textContent = error.message;
    errorBanner.hidden = false;
  } finally {
    button.disabled = false;
    deletingId = null;
  }
});

loadBooks();
