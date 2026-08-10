// ===== Global Search =====
document.addEventListener('DOMContentLoaded', function() {
    const searchInput = document.getElementById('busca-global');
    const searchResults = document.getElementById('busca-resultados');

    if (searchInput && searchResults) {
        let timeout;
        searchInput.addEventListener('input', function() {
            clearTimeout(timeout);
            const q = this.value.trim();
            if (q.length < 2) {
                searchResults.classList.remove('show');
                return;
            }
            timeout = setTimeout(() => {
                fetch('/api/busca?q=' + encodeURIComponent(q))
                    .then(r => r.json())
                    .then(data => {
                        if (data.length === 0) {
                            searchResults.classList.remove('show');
                            return;
                        }
                        searchResults.innerHTML = data.map(item =>
                            `<a href="${item.url}" class="search-result-item">
                                <small>${item.tipo}</small>
                                <div>${item.titulo}</div>
                            </a>`
                        ).join('');
                        searchResults.classList.add('show');
                    });
            }, 300);
        });

        document.addEventListener('click', function(e) {
            if (!searchInput.contains(e.target) && !searchResults.contains(e.target)) {
                searchResults.classList.remove('show');
            }
        });
    }

    // ===== Auto-hide flash messages =====
    document.querySelectorAll('.flash-msg').forEach(msg => {
        setTimeout(() => {
            msg.style.opacity = '0';
            msg.style.transform = 'translateY(-10px)';
            setTimeout(() => msg.remove(), 300);
        }, 5000);
    });
});
