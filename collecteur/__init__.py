"""Agent Collecteur : un module par territoire."""

# Utiliser les certificats de confiance du système (Windows, Linux…) plutôt que la liste
# fournie avec Python. Indispensable quand un antivirus (ex. Norton) inspecte les connexions
# HTTPS ; la vérification de sécurité reste active.
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass
