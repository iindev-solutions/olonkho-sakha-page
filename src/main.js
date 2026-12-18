import "./styles.css";

const TEXT_SWAP_DELAY = 170;

function readWorldData() {
  const source = document.getElementById("world-data");
  if (!source) {
    return null;
  }

  try {
    return JSON.parse(source.textContent);
  } catch {
    return null;
  }
}

function initSigilSwitcher() {
  const switcher = document.querySelector(".card--worlds");
  const worlds = readWorldData();
  if (!switcher || !worlds) {
    return;
  }

  const options = Array.from(switcher.querySelectorAll("[data-sigil-option]"));
  const images = Array.from(switcher.querySelectorAll("[data-world-image]"));
  const readout = switcher.querySelector(".sigil-readout");
  const nameNode = switcher.querySelector("[data-sigil-name]");
  const translationNode = switcher.querySelector("[data-sigil-ru]");
  const lineNode = switcher.querySelector("[data-sigil-line]");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let pendingSwap = null;

  const applyText = (world) => {
    nameNode.textContent = world.name;
    translationNode.textContent = world.translation;
    lineNode.textContent = world.line;
  };

  const activate = (key) => {
    const world = worlds[key];
    if (!world) {
      return;
    }

    options.forEach((option) => {
      const isActive = option.dataset.sigilOption === key;
      option.classList.toggle("is-active", isActive);
      option.setAttribute("aria-pressed", String(isActive));
    });

    images.forEach((image) => {
      image.classList.toggle("is-active", image.dataset.worldImage === key);
    });

    window.clearTimeout(pendingSwap);
    if (reduceMotion) {
      applyText(world);
      return;
    }

    switcher.classList.add("is-fading");
    pendingSwap = window.setTimeout(() => {
      applyText(world);
      switcher.classList.remove("is-fading");
    }, TEXT_SWAP_DELAY);
  };

  options.forEach((option) => {
    option.addEventListener("click", () => activate(option.dataset.sigilOption));
  });
}

function initWorldTabs() {
  const tabs = Array.from(document.querySelectorAll("[data-world-tab]"));
  const panels = Array.from(document.querySelectorAll(".world-panel"));
  const visual = document.querySelector("[data-world-visual]");
  if (!tabs.length || !visual) {
    return;
  }

  const artworks = Array.from(visual.querySelectorAll("[data-world-art]"));

  const activate = (key, shouldFocus) => {
    tabs.forEach((tab) => {
      const isActive = tab.dataset.worldTab === key;
      tab.classList.toggle("is-active", isActive);
      tab.setAttribute("aria-selected", String(isActive));
      tab.tabIndex = isActive ? 0 : -1;
      if (isActive && shouldFocus) {
        tab.focus();
      }
    });

    panels.forEach((panel) => {
      const isActive = panel.id === `world-panel-${key}`;
      panel.hidden = !isActive;
      panel.classList.toggle("is-active", isActive);
    });

    visual.dataset.worldVisual = key;
    artworks.forEach((artwork) => {
      artwork.classList.toggle("is-active", artwork.dataset.worldArt === key);
    });
  };

  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => activate(tab.dataset.worldTab, false));
    tab.addEventListener("keydown", (event) => {
      let nextIndex = null;

      if (event.key === "ArrowDown" || event.key === "ArrowRight") {
        nextIndex = (index + 1) % tabs.length;
      } else if (event.key === "ArrowUp" || event.key === "ArrowLeft") {
        nextIndex = (index - 1 + tabs.length) % tabs.length;
      } else if (event.key === "Home") {
        nextIndex = 0;
      } else if (event.key === "End") {
        nextIndex = tabs.length - 1;
      }

      if (nextIndex === null) {
        return;
      }

      event.preventDefault();
      activate(tabs[nextIndex].dataset.worldTab, true);
    });
  });
}

function buildVoiceWave() {
  const container = document.querySelector("[data-wave]");
  if (!container) {
    return;
  }

  const barCount = 72;
  const fragment = document.createDocumentFragment();

  for (let index = 0; index < barCount; index += 1) {
    const progress = index / (barCount - 1);
    const envelope = 0.52 + 0.48 * Math.sin(Math.PI * progress) ** 0.7;
    const syllables = Math.abs(Math.sin(index * 0.31 + 0.6));
    const undertone = Math.abs(Math.sin(index * 0.13 + 1.4));
    const detail = Math.abs(Math.sin(index * 0.83 + 2.1));
    const level = envelope * (0.24 + 0.42 * syllables + 0.2 * undertone + 0.16 * detail);
    const height = Math.round(Math.min(1, Math.max(0.15, level)) * 100);

    const bar = document.createElement("span");
    bar.className = "wave-bar";
    bar.style.setProperty("--h", `${height}%`);
    bar.style.setProperty("--dur", `${(2.8 + (index % 7) * 0.32).toFixed(2)}s`);
    bar.style.setProperty("--delay", `${(-(index % 11) * 0.37).toFixed(2)}s`);
    fragment.appendChild(bar);
  }

  container.appendChild(fragment);
}

function initReveal() {
  const elements = Array.from(document.querySelectorAll("[data-reveal]"));
  if (!elements.length) {
    return;
  }

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduceMotion || !("IntersectionObserver" in window)) {
    elements.forEach((element) => element.classList.add("is-visible"));
    return;
  }

  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) {
          return;
        }

        entry.target.classList.add("is-visible");
        observer.unobserve(entry.target);
      });
    },
    { rootMargin: "0px 0px -8% 0px", threshold: 0.08 },
  );

  elements.forEach((element) => observer.observe(element));
}

initSigilSwitcher();
initWorldTabs();
buildVoiceWave();
initReveal();
