/**
 * Vitalis AI — FuseButton Component
 * Adapted from React Bits FuseButton Micro-Interaction
 * 
 * Features:
 * - Outline hairline SVG fuse that burns along the rounded perimeter
 * - Crossfading state labels (idle -> armed/undo -> commit)
 * - Cancelable via click or keyboard Escape
 * - Accessible ARIA attributes & keyboard focus (Enter/Space)
 * - Reduced motion support (instant commit)
 * - Pauses/resumes or undo window on deliberate confirmation
 */

class VitalisFuseButton {
  /**
   * @param {HTMLElement} element 
   * @param {Object} options
   */
  constructor(element, options = {}) {
    if (!element || element._vitalisFuseInstance) return;
    this.el = element;
    this.el._vitalisFuseInstance = this;

    this.options = Object.assign({
      durationMs: 1600,
      crossfadeMs: 200,
      radius: 20,
      strokeWidth: 1.5,
      idleLabel: this.el.getAttribute('data-label-idle') || this.el.textContent.trim() || 'Watch Recipe',
      armedLabel: this.el.getAttribute('data-label-armed') || 'Opening Recipe... (Esc to cancel)',
      committedLabel: this.el.getAttribute('data-label-commit') || 'Opening YouTube ↗',
      targetUrl: this.el.getAttribute('data-url') || '',
      accent: this.el.getAttribute('data-accent') || 'emerald',
      settle: this.el.getAttribute('data-settle') || 'reset',
      onCommit: null,
      onUndo: null,
    }, options);

    this.state = 'idle'; // 'idle' | 'armed' | 'committed' | 'settled'
    this.startTime = null;
    this.rafId = null;
    this.timerId = null;

    this._prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    this.initDOM();
    this.bindEvents();
  }

  initDOM() {
    this.el.classList.add('vitalis-fuse-btn');
    if (this.options.accent === 'amber') {
      this.el.classList.add('vitalis-fuse-btn--accent-amber');
    } else if (this.options.accent === 'cyan') {
      this.el.classList.add('vitalis-fuse-btn--accent-cyan');
    }

    this.el.setAttribute('role', 'button');
    this.el.setAttribute('tabindex', '0');
    this.el.setAttribute('aria-live', 'polite');

    // Create SVG perimeter overlay
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'vitalis-fuse-svg');
    svg.setAttribute('aria-hidden', 'true');

    const track = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    track.setAttribute('class', 'vitalis-fuse-track');
    track.setAttribute('x', '1');
    track.setAttribute('y', '1');
    track.setAttribute('width', 'calc(100% - 2px)');
    track.setAttribute('height', 'calc(100% - 2px)');
    track.setAttribute('rx', this.options.radius);
    track.setAttribute('ry', this.options.radius);
    track.setAttribute('pathLength', '100');

    const indicator = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    indicator.setAttribute('class', 'vitalis-fuse-indicator');
    indicator.setAttribute('x', '1');
    indicator.setAttribute('y', '1');
    indicator.setAttribute('width', 'calc(100% - 2px)');
    indicator.setAttribute('height', 'calc(100% - 2px)');
    indicator.setAttribute('rx', this.options.radius);
    indicator.setAttribute('ry', this.options.radius);
    indicator.setAttribute('pathLength', '100');
    indicator.style.strokeDashoffset = '100';

    svg.appendChild(track);
    svg.appendChild(indicator);

    // Create Content wrapper with crossfading labels
    const content = document.createElement('span');
    content.className = 'vitalis-fuse-content';

    const idleSpan = document.createElement('span');
    idleSpan.className = 'vitalis-fuse-label vitalis-fuse-label--idle';
    idleSpan.innerHTML = this.options.idleLabel;

    const armedSpan = document.createElement('span');
    armedSpan.className = 'vitalis-fuse-label vitalis-fuse-label--armed';
    armedSpan.innerHTML = this.options.armedLabel;

    content.appendChild(idleSpan);
    content.appendChild(armedSpan);

    this.el.innerHTML = '';
    this.el.appendChild(svg);
    this.el.appendChild(content);

    this.indicator = indicator;
    this.idleLabelEl = idleSpan;
    this.armedLabelEl = armedSpan;
  }

  bindEvents() {
    this.clickHandler = (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (this.state === 'idle') {
        this.arm();
      } else if (this.state === 'armed') {
        this.undo();
      }
    };

    this.keyHandler = (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        if (this.state === 'idle') {
          this.arm();
        } else if (this.state === 'armed') {
          this.undo();
        }
      } else if (e.key === 'Escape' && this.state === 'armed') {
        e.preventDefault();
        this.undo();
      }
    };

    this.el.addEventListener('click', this.clickHandler);
    this.el.addEventListener('keydown', this.keyHandler);
  }

  arm() {
    if (this.state !== 'idle') return;

    if (this._prefersReducedMotion) {
      // Instant commit when reduced motion is preferred
      this.commit();
      return;
    }

    this.state = 'armed';
    this.el.classList.add('is-armed');
    this.startTime = performance.now();

    const animate = (time) => {
      if (this.state !== 'armed') return;

      const elapsed = time - this.startTime;
      const progress = Math.min(elapsed / this.options.durationMs, 1);

      // Dash offset reduces from 100 to 0 (fuse burning around outline)
      const offset = 100 - (progress * 100);
      this.indicator.style.strokeDashoffset = offset.toFixed(2);

      if (progress < 1) {
        this.rafId = requestAnimationFrame(animate);
      } else {
        this.commit();
      }
    };

    this.rafId = requestAnimationFrame(animate);
  }

  undo() {
    if (this.state !== 'armed') return;

    if (this.rafId) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }

    this.state = 'idle';
    this.el.classList.remove('is-armed');
    this.indicator.style.strokeDashoffset = '100';

    if (typeof this.options.onUndo === 'function') {
      this.options.onUndo(this);
    }
  }

  commit() {
    if (this.rafId) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }

    this.state = 'committed';
    this.el.classList.remove('is-armed');
    this.el.classList.add('is-committed');
    this.indicator.style.strokeDashoffset = '0';
    this.armedLabelEl.innerHTML = this.options.committedLabel;

    // Execute target action
    const targetUrl = this.options.targetUrl || this.el.getAttribute('data-url');
    if (targetUrl) {
      try {
        window.open(targetUrl, '_blank', 'noopener,noreferrer');
      } catch (err) {
        console.warn('Could not open URL in new tab:', err);
      }
    }

    if (typeof this.options.onCommit === 'function') {
      this.options.onCommit(this, targetUrl);
    }

    // Settle behavior
    setTimeout(() => {
      if (this.options.settle === 'reset') {
        this.reset();
      }
    }, 700);
  }

  reset() {
    this.state = 'idle';
    this.el.classList.remove('is-armed', 'is-committed');
    this.indicator.style.strokeDashoffset = '100';
    this.armedLabelEl.innerHTML = this.options.armedLabel;
  }

  destroy() {
    if (this.rafId) cancelAnimationFrame(this.rafId);
    this.el.removeEventListener('click', this.clickHandler);
    this.el.removeEventListener('keydown', this.keyHandler);
    delete this.el._vitalisFuseInstance;
  }

  /**
   * Helper to attach VitalisFuseButton to elements with data-fuse-btn attribute
   */
  static attachAll(container = document) {
    const buttons = container.querySelectorAll('[data-fuse-btn]');
    buttons.forEach((btn) => {
      if (!btn._vitalisFuseInstance) {
        new VitalisFuseButton(btn);
      }
    });
  }
}

// Auto-initialize when DOM is ready
if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => VitalisFuseButton.attachAll());
  } else {
    VitalisFuseButton.attachAll();
  }
}

// Export for global usage
if (typeof window !== 'undefined') {
  window.VitalisFuseButton = VitalisFuseButton;
}
