const API_BASE = "/api";
const TOKEN_KEY = "nutriscan_token";
const AUTH_PAGES = new Set(["index.html", "register.html", ""]);
const PROTECTED_PAGES = new Set(["dashboard.html", "history.html", "profile.html", "scan-result.html"]);

document.addEventListener("DOMContentLoaded", () => {
  wirePasswordToggles();
  applyUserChrome(getCachedUser());
  routePage();
});

function routePage() {
  const page = location.pathname.split("/").pop();
  const token = getToken();
  if (PROTECTED_PAGES.has(page) && !token) {
    location.href = "index.html";
    return;
  }
  if (AUTH_PAGES.has(page) && token) {
    location.href = "dashboard.html";
    return;
  }
  if (page === "index.html" || page === "") wireLogin();
  if (page === "register.html") wireRegister();
  if (page === "dashboard.html") wireDashboard();
  if (page === "history.html") wireHistory();
  if (page === "profile.html") wireProfile();
  if (page === "scan-result.html") wireScanResult();
}

function wirePasswordToggles() {
  document.querySelectorAll("[data-toggle-password]").forEach(btn =>
    btn.addEventListener("click", () => {
      const input = document.getElementById(btn.dataset.togglePassword);
      if (!input) return;
      input.type = input.type === "password" ? "text" : "password";
      btn.textContent = input.type === "password" ? "Show" : "Hide";
    })
  );
}

function wireLogin() {
  const form = document.getElementById("loginForm");
  if (!form) return;
  form.addEventListener("submit", async e => {
    e.preventDefault();
    try {
      const data = await api("/auth/login", {
        method: "POST",
        body: {
          email: document.getElementById("loginEmail").value,
          password: document.getElementById("loginPassword").value
        }
      });
      saveSession(data);
      location.href = "dashboard.html";
    } catch (err) {
      showToast(err.message);
    }
  });
}

function wireRegister() {
  const form = document.getElementById("registerForm");
  if (!form) return;
  form.addEventListener("submit", async e => {
    e.preventDefault();
    const password = document.getElementById("registerPassword").value;
    const confirm = document.getElementById("registerConfirm").value;
    if (password !== confirm) {
      showToast("Passwords do not match.");
      return;
    }
    try {
      const data = await api("/auth/register", {
        method: "POST",
        body: {
          name: document.getElementById("registerName").value,
          email: document.getElementById("registerEmail").value,
          password,
          confirm_password: confirm
        }
      });
      saveSession(data);
      location.href = "dashboard.html";
    } catch (err) {
      showToast(err.message);
    }
  });
}

function wireDashboard() {
  loadDashboard();
  wireScanUpload();
  document.querySelectorAll(".avatar").forEach(el => {
    el.title = "Sign out";
    el.style.cursor = "pointer";
    el.addEventListener("click", logout);
  });
}

async function loadDashboard() {
  try {
    const data = await api("/dashboard");
    saveCachedUser(data.user);
    applyUserChrome(data.user);

    const dateEl = document.getElementById("todayLabel");
    if (dateEl) dateEl.textContent = data.today_label;

    const list = document.getElementById("todayFoodList");
    if (list) {
      list.innerHTML = data.today.meals.length
        ? data.today.meals.map(mealRow).join("")
        : `<p class="demo-note">No meals yet today. Upload a food photo to scan with Groq AI.</p>`;
    }

    const totals = data.today.totals;
    const target = data.today.calorie_target;
    setText("consumedKcal", formatNumber(totals.calories));
    setText("goalKcal", `of ${formatNumber(target)} kcal`);
    setText("goalPercent", `${data.today.percent}%`);
    setText("remainingKcal", `${formatNumber(data.today.remaining)} kcal`);

    const bar = document.getElementById("goalBar");
    if (bar) bar.style.width = `${data.today.percent}%`;

    const donut = document.querySelector(".donut");
    if (donut) {
      donut.style.background = `conic-gradient(var(--green) 0 ${data.today.percent}%, #1c2823 ${data.today.percent}% 100%)`;
    }

    setText("proteinToday", formatNumber(totals.protein));
    setText("carbsToday", formatNumber(totals.carbs));
    setText("fatToday", formatNumber(totals.fat));
    setText("fiberToday", formatNumber(totals.fiber));
    setText("statCalories", formatNumber(totals.calories));
    setText("statProtein", formatNumber(totals.protein));
    setText("statCarbs", formatNumber(totals.carbs));
    setText("statFat", formatNumber(totals.fat));

    const chart = document.getElementById("weeklyChart");
    if (chart) {
      chart.innerHTML = data.weekly
        .map(item => {
          const h = Math.max(8, Math.round((item.calories / data.weekly_max) * 100));
          return `<div class="bar-item"><i style="height:${h}%"></i><small>${escapeHtml(item.label)}</small></div>`;
        })
        .join("");
    }
  } catch (err) {
    if (err.status === 401) {
      logout();
      return;
    }
    showToast(err.message);
  }
}

function wireScanUpload() {
  const file = document.getElementById("foodImage");
  const preview = document.getElementById("previewImage");
  const content = document.getElementById("uploadContent");
  const zone = document.getElementById("dropZone");
  const btn = document.getElementById("analyzeBtn");
  const detailsPanel = document.getElementById("scanDetailsPanel");
  const dishInput = document.getElementById("dishNameInput");
  if (!file || !btn) return;

  let selectedFile = null;

  const onFileSelected = f => {
    if (!showPreview(f, preview, content)) return;
    selectedFile = f;
    if (detailsPanel) {
      detailsPanel.classList.remove("hidden");
      if (dishInput && !dishInput.value) dishInput.focus();
    }
  };

  file.addEventListener("change", () => {
    if (file.files[0]) onFileSelected(file.files[0]);
  });

  zone.addEventListener("dragover", e => {
    e.preventDefault();
    zone.classList.add("dragging");
  });
  zone.addEventListener("dragleave", () => zone.classList.remove("dragging"));
  zone.addEventListener("drop", e => {
    e.preventDefault();
    zone.classList.remove("dragging");
    const f = e.dataTransfer.files[0];
    if (f) {
      try {
        file.files = e.dataTransfer.files;
      } catch {}
      onFileSelected(f);
    }
  });

  btn.addEventListener("click", async () => {
    const uploadFile = selectedFile || file.files[0];
    if (!uploadFile) {
      showToast("Please choose a food image first.");
      return;
    }

    const dishName = (dishInput ? dishInput.value : "").trim();
    if (dishName.length < 2) {
      if (detailsPanel) detailsPanel.classList.remove("hidden");
      showToast("Please enter the name of the dish.");
      if (dishInput) dishInput.focus();
      return;
    }

    const mealType = document.querySelector("input[name='mealType']:checked")?.value;
    if (!mealType) {
      showToast("Please select Breakfast, Lunch, Dinner, or Snack.");
      return;
    }

    const isDeepFried = document.querySelector("input[name='isDeepFried']:checked")?.value;
    if (!isDeepFried) {
      showToast("Please select whether the dish is deep fried or not.");
      return;
    }

    btn.disabled = true;
    btn.textContent = "Analyzing with Groq AI…";
    const stopLoader = startAnalyzeLoader(dishName, mealType, isDeepFried === "yes");
    try {
      const form = new FormData();
      form.append("image", uploadFile);
      form.append("dish_name", dishName);
      form.append("meal_type", mealType);
      form.append("is_deep_fried", isDeepFried);

      const result = await api("/analyze", { method: "POST", body: form });
      sessionStorage.setItem("nutriscan_last_scan", JSON.stringify(result));
      location.href = "scan-result.html";
    } catch (err) {
      stopLoader();
      if (err.status === 401) {
        logout();
        return;
      }
      showToast(err.message);
      btn.disabled = false;
      btn.innerHTML = "✦ Analyze Food";
    }
  });
}

function startAnalyzeLoader(dishName, mealType, isDeepFried) {
  const overlay = document.getElementById("analyzeOverlay");
  const stepEl = document.getElementById("analyzeStepText");
  if (!overlay) return () => {};

  setText("loaderDishChip", dishName);
  setText("loaderMealChip", mealType);
  setText("loaderFriedChip", isDeepFried ? "Deep fried" : "Not deep fried");

  const steps = [
    "Uploading food photo & meal context…",
    "Scanning ingredients with Groq Vision AI…",
    "Checking portion size & cooking method…",
    "Calculating calories, protein, carbs, fat & fiber…"
  ];
  let idx = 0;
  if (stepEl) stepEl.textContent = steps[0];
  overlay.classList.remove("hidden");

  const timer = setInterval(() => {
    idx = (idx + 1) % steps.length;
    if (stepEl) stepEl.textContent = steps[idx];
  }, 1500);

  return () => {
    clearInterval(timer);
    overlay.classList.add("hidden");
  };
}

function showPreview(selected, preview, content) {
  if (!selected || !selected.type.startsWith("image/")) {
    showToast("Please choose a valid JPG, PNG, or WEBP image.");
    return false;
  }
  if (selected.size > 10 * 1024 * 1024) {
    showToast("Image must be smaller than 10 MB.");
    return false;
  }
  const reader = new FileReader();
  reader.onload = e => {
    preview.src = e.target.result;
    preview.classList.remove("hidden");
    content.classList.add("hidden");
  };
  reader.readAsDataURL(selected);
  return true;
}

function changeQty(amount) {
  if (typeof window._updateScanQty === "function") window._updateScanQty(amount);
}

function wireScanResult() {
  const raw = sessionStorage.getItem("nutriscan_last_scan");
  if (!raw) {
    location.href = "dashboard.html";
    return;
  }

  const scan = JSON.parse(raw);
  let quantity = Number(scan.nutrition?.quantity_g) || 150;

  populateScanFields(scan);
  renderScan(scan, quantity);

  window._updateScanQty = amount => {
    quantity = Math.max(25, Math.min(2000, quantity + amount));
    renderScan(scan, quantity);
  };

  ["manualFoodName", "manualCalories", "manualProtein", "manualCarbs", "manualFat", "manualFiber"].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("input", () => renderScan(scan, quantity));
  });

  const save = document.getElementById("saveMealBtn");
  const form = document.getElementById("manualNutritionForm");
  if (save) {
    save.addEventListener("click", async () => {
      const name = document.getElementById("manualFoodName").value.trim();
      if (!name) {
        showToast("Enter the food name.");
        return;
      }
      if (form && !form.reportValidity()) return;

      const val = id => Number(document.getElementById(id).value || 0);
      save.disabled = true;
      save.textContent = "Saving meal…";
      try {
        await api("/meals", {
          method: "POST",
          body: {
            food_name: name,
            meal_type: scan.meal_type || "Meal",
            is_deep_fried: Boolean(scan.is_deep_fried),
            quantity_g: quantity,
            calories: val("manualCalories"),
            protein: val("manualProtein"),
            carbs: val("manualCarbs"),
            fat: val("manualFat"),
            fiber: val("manualFiber"),
            image_filename: scan.image_filename,
            ai_notes: scan.prediction?.note || ""
          }
        });
        sessionStorage.removeItem("nutriscan_last_scan");
        showToast("Meal added to your food history.");
        setTimeout(() => (location.href = "dashboard.html"), 700);
      } catch (err) {
        if (err.status === 401) {
          logout();
          return;
        }
        showToast(err.message);
        save.disabled = false;
        save.textContent = "Add to today's food";
      }
    });
  }
}

function populateScanFields(scan) {
  const per = scan.nutrition?.per_100g || {};
  const foodName = scan.prediction?.food_name || scan.nutrition?.food_name || "";

  const setVal = (id, v) => {
    const el = document.getElementById(id);
    if (el && v != null) el.value = v;
  };
  setVal("manualFoodName", foodName);
  setVal("manualCalories", per.calories ?? 0);
  setVal("manualProtein", per.protein ?? 0);
  setVal("manualCarbs", per.carbs ?? 0);
  setVal("manualFat", per.fat ?? 0);
  setVal("manualFiber", per.fiber ?? 0);

  const photo = document.getElementById("resultPhoto");
  const icon = document.getElementById("resultIcon");
  if (scan.image_url && photo) {
    photo.src = scan.image_url;
    photo.classList.remove("hidden");
    if (icon) icon.classList.add("hidden");
  } else if (icon) {
    icon.textContent = scan.prediction?.emoji || "🍽️";
  }

  setText("resultMealType", scan.meal_type || "Meal");

  const friedTag = document.getElementById("resultFriedTag");
  if (friedTag) {
    friedTag.textContent = scan.is_deep_fried ? "Deep fried" : "Not deep fried";
    friedTag.classList.toggle("warn", Boolean(scan.is_deep_fried));
  }

  const note = document.getElementById("recognizerNote");
  if (note && scan.prediction?.note) {
    note.textContent = scan.prediction.note;
  }
}

function renderScan(scan, quantity) {
  const readNum = (id, fallback) => {
    const el = document.getElementById(id);
    if (!el || el.value === "") return Number(fallback || 0);
    return Number(el.value);
  };
  const per = scan.nutrition?.per_100g || {};
  const foodInput = document.getElementById("manualFoodName");
  const displayFood = (foodInput && foodInput.value.trim()) || scan.prediction?.food_name || "Meal";

  setText("predictedFood", displayFood);
  setText("qty", `${quantity} g`);

  const factor = quantity / 100;
  const cal = readNum("manualCalories", per.calories) * factor;
  const pro = readNum("manualProtein", per.protein) * factor;
  const carb = readNum("manualCarbs", per.carbs) * factor;
  const fat = readNum("manualFat", per.fat) * factor;
  const fib = readNum("manualFiber", per.fiber) * factor;

  setText("resultCalories", formatNumber(cal));
  setText("resultProtein", formatDecimal(pro));
  setText("resultCarbs", formatDecimal(carb));
  setText("resultFat", formatDecimal(fat));
  setText("resultFiber", formatDecimal(fib));
}

function wireHistory() {
  document.querySelectorAll(".avatar").forEach(el => {
    el.title = "Sign out";
    el.style.cursor = "pointer";
    el.addEventListener("click", logout);
  });
  const buttons = document.querySelectorAll(".filter");
  buttons.forEach(btn =>
    btn.addEventListener("click", () => {
      buttons.forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      loadHistory(btn.dataset.range || "week");
    })
  );
  loadHistory("week");
}

async function loadHistory(range) {
  try {
    const data = await api(`/meals?range=${encodeURIComponent(range)}`);
    const user = getCachedUser();
    const target = user?.profile?.calorie_target || 2000;
    const groups = groupMealsByDay(data.meals);
    const root = document.getElementById("historyList");
    if (!root) return;
    if (!groups.length) {
      root.innerHTML = `<section class="card"><p class="demo-note">No meals in this range yet.</p></section>`;
      return;
    }
    root.innerHTML = groups
      .map(g => {
        const pct = target ? Math.min(100, Math.round((g.calories / target) * 100)) : 0;
        return `<section class="card"><div class="section-head"><div><h2>${g.label}</h2><p>${formatNumber(g.calories)} kcal estimated</p></div><span class="goal-badge">${pct}% of goal</span></div><div class="food-list">${g.meals.map(mealRow).join("")}</div></section>`;
      })
      .join("");
  } catch (err) {
    if (err.status === 401) {
      logout();
      return;
    }
    showToast(err.message);
  }
}

function groupMealsByDay(meals) {
  const map = new Map();
  meals.forEach(m => {
    const dt = new Date(m.created_at);
    const key = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
    if (!map.has(key)) {
      map.set(key, {
        label: dt.toLocaleDateString(undefined, { weekday: "long", day: "2-digit", month: "short" }),
        calories: 0,
        meals: []
      });
    }
    const g = map.get(key);
    g.calories += Number(m.calories);
    g.meals.push(m);
  });
  return [...map.values()];
}

function wireProfile() {
  document.querySelectorAll(".avatar").forEach(el => {
    el.title = "Sign out";
    el.style.cursor = "pointer";
    el.addEventListener("click", logout);
  });
  fillProfile(getCachedUser());
  api("/profile")
    .then(d => {
      saveCachedUser(d.user);
      fillProfile(d.user);
    })
    .catch(err => {
      if (err.status === 401) {
        logout();
        return;
      }
      showToast(err.message);
    });

  const form = document.getElementById("profileForm");
  if (!form) return;
  form.addEventListener("submit", async e => {
    e.preventDefault();
    try {
      const d = await api("/profile", {
        method: "PUT",
        body: {
          name: document.getElementById("profileName").value,
          age: document.getElementById("profileAge").value,
          height_cm: document.getElementById("profileHeight").value,
          weight_kg: document.getElementById("profileWeight").value,
          activity_level: document.getElementById("profileActivity").value,
          goal: document.querySelector("input[name='goal']:checked")?.value
        }
      });
      saveCachedUser(d.user);
      fillProfile(d.user);
      showToast("Profile saved.");
    } catch (err) {
      if (err.status === 401) {
        logout();
        return;
      }
      showToast(err.message);
    }
  });
}

function fillProfile(u) {
  if (!u) return;
  applyUserChrome(u);
  setText("profileDisplayName", u.name);
  setText("profileDisplayEmail", u.email);
  const fields = [
    ["profileName", u.name],
    ["profileAge", u.profile?.age],
    ["profileHeight", u.profile?.height_cm],
    ["profileWeight", u.profile?.weight_kg],
    ["profileActivity", u.profile?.activity_level]
  ];
  fields.forEach(([id, v]) => {
    const el = document.getElementById(id);
    if (el && v != null) el.value = v;
  });
  document
    .querySelectorAll("input[name='goal']")
    .forEach(i => (i.checked = i.value === (u.profile?.goal || "Maintain weight")));
  setText("calorieTarget", `${formatNumber(u.profile?.calorie_target || 2000)} kcal`);
}

function mealRow(m) {
  const friedText = m.is_deep_fried ? " · Deep fried" : "";
  return `<div class="food-row"><span class="food-emoji">${escapeHtml(m.emoji || "🍽️")}</span><div><strong>${escapeHtml(m.food_name)}</strong><small>${escapeHtml(m.meal_type || "Meal")}${friedText} · ${formatNumber(m.quantity_g)} g · P ${formatDecimal(m.protein)}g · C ${formatDecimal(m.carbs)}g · F ${formatDecimal(m.fat)}g</small></div><b>${formatNumber(m.calories)} kcal</b></div>`;
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  let body = options.body;
  if (body && !(body instanceof FormData) && typeof body !== "string") {
    body = JSON.stringify(body);
  }
  if (typeof body === "string" && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(API_BASE + path, { ...options, headers, body });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const err = new Error(data.error || data.message || "Request failed.");
    err.status = response.status;
    throw err;
  }
  return data;
}

function saveSession(d) {
  localStorage.setItem(TOKEN_KEY, d.token);
  saveCachedUser(d.user);
}
function saveCachedUser(u) {
  localStorage.setItem("nutriscan_user", JSON.stringify(u));
}
function getCachedUser() {
  try {
    return JSON.parse(localStorage.getItem("nutriscan_user") || "null");
  } catch {
    return null;
  }
}
function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}
async function logout() {
  try {
    await api("/auth/logout", { method: "POST" });
  } catch {}
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem("nutriscan_user");
  location.href = "index.html";
}
function applyUserChrome(u) {
  if (!u) return;
  document.querySelectorAll(".avatar,.large-avatar").forEach(el => (el.textContent = u.initials || "NS"));
}
function setText(id, v) {
  const el = document.getElementById(id);
  if (el) el.textContent = v;
}
function formatNumber(v) {
  return Math.round(Number(v) || 0).toLocaleString();
}
function formatDecimal(v) {
  const num = Number(v) || 0;
  return Number.isInteger(num) ? String(num) : num.toFixed(1);
}
function escapeHtml(v) {
  return String(v ?? "").replace(
    /[&<>"']/g,
    c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );
}
function showToast(msg) {
  const t = document.getElementById("toast");
  if (!t) {
    alert(msg);
    return;
  }
  t.textContent = msg;
  t.classList.add("show");
  setTimeout(() => t.classList.remove("show"), 3000);
}
