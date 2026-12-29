function populateSwapConfig(config) {
    document.getElementById('swap-enabled').checked = config.enabled !== false;
    document.getElementById('swap-wanted').value = (config.wanted || []).join('\n');
    document.getElementById('swap-subreddit').value = config.subreddit || 'fragranceswap';
    document.getElementById('swap-check-interval').value = config.check_interval || 300;
}

async function handleSwapConfigSubmit(e) {
    e.preventDefault();

    const config = {
        enabled: document.getElementById('swap-enabled').checked,
        wanted: document.getElementById('swap-wanted').value
            .split('\n')
            .map(entry => entry.trim())
            .filter(entry => entry),
        subreddit: document.getElementById('swap-subreddit').value.trim(),
        check_interval: parseInt(document.getElementById('swap-check-interval').value)
    };

    try {
        setLoading('swap-form', true);
        await saveSwapConfig(config);
        const refreshedConfig = await loadConfig(true);
        if (refreshedConfig) {
            populateSwapConfig(refreshedConfig.swap_monitoring || {});
        }
    } catch (error) {
        // Error already shown
    } finally {
        setLoading('swap-form', false);
    }
}

async function loadSwapListings() {
    const container = document.getElementById('swap-listings');
    if (!container) return;

    try {
        const listings = await ConfigService.getSwapListings();
        if (listings.length === 0) {
            container.innerHTML = '<p class="card-subtitle">No matches yet</p>';
            return;
        }
        container.innerHTML = listings.map(listing => `
            <div class="form-group">
                <strong>${escapeHtml(listing.wanted)}</strong>
                <div>${escapeHtml(listing.listing_text || listing.title)}</div>
                <small>
                    u/${escapeHtml(listing.author || 'unknown')} -
                    <a href="${escapeHtml(listing.url || '')}" target="_blank" rel="noopener">View on Reddit</a>
                </small>
            </div>
        `).join('');
    } catch (error) {
        container.innerHTML = '<p class="card-subtitle">Could not load matches</p>';
    }
}
