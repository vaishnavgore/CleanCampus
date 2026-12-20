(function () {
    const root = document.documentElement;
    root.classList.add("js-anim");

    const savedTheme = localStorage.getItem("cleancampus-theme");
    if (savedTheme === "dark") {
        root.setAttribute("data-theme", "dark");
    }

    const reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    function getCsrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute("content") : "";
    }

    // Floating Toast Helper (exposed globally for page scripts)
    function showToast(message, type) {
        const stack = document.getElementById("toast-stack");
        if (!stack || !message) return;
        const el = document.createElement("div");
        el.className = "toast" + (type ? ` toast-${type}` : "");
        el.textContent = message;
        stack.appendChild(el);
        setTimeout(() => {
            el.classList.add("is-leaving");
            setTimeout(() => el.remove(), 220);
        }, 2800);
    }
    window.ccToast = showToast;

    if ("serviceWorker" in navigator) {
        navigator.serviceWorker.register("/sw.js").catch(() => {});
    }

    let deferredPrompt = null;
    const installBtn = document.querySelector("[data-install-pwa]");
    window.addEventListener("beforeinstallprompt", function (e) {
        e.preventDefault();
        deferredPrompt = e;
        if (installBtn) {
            installBtn.style.display = "inline-flex";
        }
    });

    if (installBtn) {
        installBtn.addEventListener("click", function () {
            if (!deferredPrompt) return;
            deferredPrompt.prompt();
            deferredPrompt.userChoice.finally(() => {
                deferredPrompt = null;
                installBtn.style.display = "none";
            });
        });
    }

    window.addEventListener("offline", () => showToast("You are offline — cached shell active.", "warning"));
    window.addEventListener("online", () => showToast("Back online!", "success"));

    // Native-feel top progress indicator for page transitions
    const progressEl = document.getElementById("nav-progress");
    function startNavProgress() {
        if (!progressEl) return;
        progressEl.classList.remove("done");
        progressEl.classList.add("active");
    }
    window.addEventListener("pageshow", function () {
        if (!progressEl) return;
        progressEl.classList.remove("active", "done");
    });

    document.addEventListener("submit", function () {
        startNavProgress();
    });

    // Scroll-to-top FAB
    const scrollTopBtn = document.getElementById("scroll-top-btn");
    if (scrollTopBtn) {
        window.addEventListener("scroll", function () {
            scrollTopBtn.classList.toggle("visible", window.scrollY > 360);
        }, { passive: true });
        scrollTopBtn.addEventListener("click", function () {
            window.scrollTo({ top: 0, behavior: reducedMotion ? "auto" : "smooth" });
        });
    }

    // Smooth numeric count-up for KPI values
    function animateCountUp(el) {
        const raw = (el.getAttribute("data-countup") || "").trim();
        const match = raw.match(/^(-?\d+(?:\.\d+)?)(.*)$/);
        if (!match) return;

        const target = parseFloat(match[1]);
        const suffix = match[2] || "";
        const isFloat = match[1].includes(".");
        if (!Number.isFinite(target) || target === 0 || reducedMotion) {
            el.textContent = raw;
            return;
        }

        const duration = 680;
        const start = performance.now();
        function tick(now) {
            const elapsed = now - start;
            const progress = Math.min(1, elapsed / duration);
            const eased = 1 - Math.pow(1 - progress, 3);
            const current = target * eased;
            el.textContent = (isFloat ? current.toFixed(1) : Math.round(current)) + suffix;
            if (progress < 1) {
                requestAnimationFrame(tick);
            } else {
                el.textContent = raw;
            }
        }
        requestAnimationFrame(tick);
    }

    document.querySelectorAll("[data-countup]").forEach(animateCountUp);

    // Interactive Before/After comparison slider
    document.querySelectorAll("[data-ba-compare]").forEach(function (wrap) {
        const range = wrap.querySelector("[data-ba-range]");
        const afterWrap = wrap.querySelector("[data-ba-after]");
        const divider = wrap.querySelector("[data-ba-divider]");
        const handle = wrap.querySelector("[data-ba-handle]");
        if (!range || !afterWrap || !divider || !handle) return;

        function updatePos(val) {
            const pct = Math.max(5, Math.min(95, Number(val) || 50));
            afterWrap.style.clipPath = `inset(0 0 0 ${pct}%)`;
            divider.style.left = `${pct}%`;
            handle.style.left = `${pct}%`;
        }
        updatePos(range.value || 50);
        range.addEventListener("input", function () {
            updatePos(range.value);
        });
    });

    // Scroll reveal for cards marked with data-reveal
    const revealEls = document.querySelectorAll("[data-reveal]");
    if (revealEls.length > 0) {
        if (reducedMotion || !("IntersectionObserver" in window)) {
            revealEls.forEach((el) => el.classList.add("is-visible"));
        } else {
            const observer = new IntersectionObserver(
                (entries) => {
                    entries.forEach((entry) => {
                        if (entry.isIntersecting) {
                            entry.target.classList.add("is-visible");
                            observer.unobserve(entry.target);
                        }
                    });
                },
                { threshold: 0.08, rootMargin: "0px 0px -24px 0px" }
            );
            revealEls.forEach((el) => observer.observe(el));
        }
    }

    document.addEventListener("click", function (e) {
        const navLink = e.target.closest("a[href]");
        if (
            navLink &&
            !navLink.target &&
            !navLink.hasAttribute("download") &&
            navLink.origin === window.location.origin &&
            !navLink.getAttribute("href").startsWith("#")
        ) {
            startNavProgress();
        }

        const menuBtn = e.target.closest("[data-toggle-menu]");
        if (menuBtn) {
            const nav = document.getElementById("nav-collapse");
            if (nav) nav.classList.toggle("open");
            return;
        }

        const themeBtn = e.target.closest("[data-toggle-theme]");
        if (themeBtn) {
            const isDark = root.getAttribute("data-theme") === "dark";
            const next = isDark ? "light" : "dark";
            if (next === "dark") {
                root.setAttribute("data-theme", "dark");
            } else {
                root.removeAttribute("data-theme");
            }
            localStorage.setItem("cleancampus-theme", next);
            window.dispatchEvent(new CustomEvent("cleancampus:theme", { detail: { theme: next } }));
            return;
        }

        const pwdToggle = e.target.closest("[data-toggle-password]");
        if (pwdToggle) {
            const targetId = pwdToggle.getAttribute("data-toggle-password");
            const input = document.getElementById(targetId);
            if (input) {
                const isPwd = input.type === "password";
                input.type = isPwd ? "text" : "password";
                pwdToggle.setAttribute("aria-pressed", String(isPwd));
                pwdToggle.setAttribute("aria-label", isPwd ? "Hide password" : "Show password");
                pwdToggle.innerHTML = isPwd
                    ? '<svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/></svg>'
                    : '<svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>';
            }
            return;
        }

        const shareBtn = e.target.closest("[data-share-url]");
        if (shareBtn) {
            const url = shareBtn.getAttribute("data-share-url") || window.location.href;
            const title = shareBtn.getAttribute("data-share-title") || "CleanCampus Report";
            if (navigator.share) {
                navigator.share({ title: title, url: url }).catch(() => {});
            } else if (navigator.clipboard) {
                navigator.clipboard.writeText(url)
                    .then(() => showToast("Ticket link copied to clipboard!", "success"))
                    .catch(() => showToast("Copy failed — copy URL from address bar.", "warning"));
            }
            return;
        }

        const closeFlash = e.target.closest("[data-close-flash]");
        if (closeFlash) {
            const flash = closeFlash.parentElement;
            flash.classList.add("is-leaving");
            setTimeout(() => flash.remove(), 220);
            return;
        }

        const upvoteBtn = e.target.closest("[data-upvote-id]");
        if (upvoteBtn) {
            const id = upvoteBtn.getAttribute("data-upvote-id");
            upvoteBtn.classList.remove("is-popped");
            void upvoteBtn.offsetWidth;
            upvoteBtn.classList.add("is-popped");
            fetch(`/api/reports/${encodeURIComponent(id)}/upvote`, {
                method: "POST",
                headers: { "X-CSRF-Token": getCsrfToken() },
            })
                .then((res) => {
                    if (res.status === 404 || res.status === 401 || res.status === 403) {
                        window.location.href = "/auth/login";
                        return null;
                    }
                    return res.json();
                })
                .then((data) => {
                    if (!data) return;
                    const countEl = upvoteBtn.querySelector("[data-upvote-count]");
                    if (countEl && typeof data.upvotes === "number") {
                        countEl.textContent = data.upvotes;
                    }
                    upvoteBtn.classList.add("is-voted");
                    if (data.already_voted) {
                        upvoteBtn.title = "You already confirmed this issue";
                        showToast("You already confirmed this issue.", "warning");
                    } else {
                        showToast("Confirmed! Priority vote added.", "success");
                    }
                })
                .catch(() => showToast("Could not update vote right now.", "danger"));
        }
    });
})();
