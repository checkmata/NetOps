# NetOps — diagnostic d’incidents réseau

Un lien tombe et la session BGP disparaît quelques secondes plus tard. Quel incident examiner en premier ? NetOps classe des hypothèses à partir des observations, cite les preuves et retrouve la procédure correspondante. L’opérateur décide de l’intervention.

~~~mermaid
flowchart LR
  A["Métriques, journaux, état"] --> B["API de diagnostic"]
  B --> C["Corrélation par équipement"]
  C --> D["Cause probable et procédure"]
  C --> E["Données insuffisantes ou causes concurrentes"]
  D --> F["Validation par l’opérateur"]
~~~

## Essayer le projet

Avec Python 3.12, depuis le dépôt, créer puis activer un environnement virtuel.

~~~bash
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
~~~

Ouvrir http://127.0.0.1:8000/docs et envoyer cet exemple à POST /diagnose.

~~~json
{"device":"edge-lab","state":{"carrier":"down","bgp":"idle"},"metrics":{"carrier_changes":2,"bgp_resets":3},"logs":["WAN link down"]}
~~~

Le lien physique dispose de trois sources concordantes et BGP de deux. La réponse propose wan_carrier, cite les observations et recommande de vérifier le port du pair. Le classement compte les **types de sources distincts**. Plusieurs copies d’un même journal comptent pour une seule source. Deux hypothèses à égalité restent visibles. Une source isolée donne un diagnostic insuffisant.

## Données et limites

Fournir un instantané concernant un équipement et une même fenêtre d’observation. Les compteurs de changements et réinitialisations sont les deltas sur cette fenêtre. Les pourcentages sont exprimés de 0 à 100. Le catalogue [runbooks.json](runbooks.json) définit les champs, les seuils, les messages reconnus et la procédure pour chaque famille de panne. Les messages d’autres formats demandent une normalisation en amont.

## Explication facultative par modèle local

Avec Ollama déjà configuré sur la machine du serveur API, définir NETOPS_MODEL au nom du modèle installé et appeler POST /diagnose?narrative=true. Le modèle reçoit les preuves sélectionnées pour en rédiger un résumé. Le classement et la procédure restent déterministes. Si le modèle est indisponible, model_summary vaut null et le diagnostic reste accessible. Le service ne se connecte à aucun routeur pour modifier sa configuration.

## Rejouer les tests

~~~bash
python evaluate.py
~~~

Le test démarre une API locale temporaire, envoie les [20 scénarios synthétiques](scenarios.json) par HTTP et vérifie les résultats attendus. Ils couvrent huit familles de panne, les observations insuffisantes et les causes concurrentes. Ce test de régression ne mesure ni la précision sur de nouveaux incidents ni le gain de temps d’un opérateur.

## Docker

~~~bash
docker build --platform linux/amd64 -t netops .
docker run --rm -p 127.0.0.1:8000:8000 netops
~~~

Le mode standard fonctionne hors ligne après installation des dépendances. Le serveur Ollama facultatif doit être accessible depuis la boucle locale du processus API.
## Observer une vraie perte de lien dans un labo isolé

Sous Linux ou WSL2 avec iproute2 et les droits de création de namespaces, le scénario suivant crée deux interfaces virtuelles dans un namespace temporaire. Il désactive le pair, lit la porteuse et la variation du compteur du noyau, puis supprime le namespace. L’API doit être joignable depuis le terminal qui exécute curl.

~~~bash
sudo bash lab/link-loss.sh | curl --fail-with-body -sS -H 'Content-Type: application/json' --data-binary @- http://127.0.0.1:8000/diagnose
~~~

Résultat attendu : wan_carrier avec les deux observations mesurées. La porteuse et son compteur proviennent du même noyau et ne constituent pas deux confirmations indépendantes.

## Importer des observations Prometheus et Loki

Le convertisseur accepte la réponse JSON d’une requête instantanée Prometheus (vector), celle d’une requête Loki (streams) et un état horodaté de l’équipement, par exemple `{"device":"edge1","timestamp":1700000050,"state":{"carrier":"down"}}`. Utiliser le label device sur chaque série et flux, et une série agrégée par métrique et équipement, par exemple netops_carrier_changes. Pour un compteur cumulatif, exporter sa variation sur la fenêtre via une règle d’enregistrement. Les bornes sont en secondes Unix. Le convertisseur filtre les observations par équipement et fenêtre, puis conserve les 64 derniers messages.

~~~bash
# Utiliser des fichiers JSON situés dans le dossier courant ou ses sous-dossiers.
python monitoring.py edge1 1700000000 1700000060 prom.json loki.json state.json
~~~

## V4 — Historique et exercice de rétablissement

Avec `--services`, chaque séquence complète écrit dans Loki un événement de rétablissement. Le quatrième panneau Grafana affiche la durée entre la première observation de la route de secours et le retour observé de la route principale. Cette durée inclut le temps passé sur le secours. Elle ne mesure ni une interruption de service ni le temps de convergence BGP. L’historique dépend de la conservation des données Loki. Utiliser `docker compose stop` pour conserver les conteneurs.

### Exercice Ansible isolé

Après examen du plan `primary_admin_down` dans `/review`, l’opérateur peut confirmer séparément un exercice local. L’API ne lance jamais Ansible. Le playbook crée un espace réseau Linux temporaire, vérifie que son interface fictive est désactivée, la réactive et contrôle le drapeau UP avant de supprimer cet espace. Il ne modifie aucun équipement VitalStream. La confirmation est un paramètre explicite, sans authentification ni liaison cryptographique à la revue.

Sur Linux ou WSL avec Python 3.12, iproute2 et les droits nécessaires aux espaces réseau, depuis la racine du dépôt, utiliser un environnement virtuel activé et de confiance.

~~~bash
python -m pip install 'ansible-core>=2.18,<2.20'
ansible-playbook -i localhost, lab/recover.yml --syntax-check
sudo "$(command -v ansible-playbook)" -i localhost, lab/recover.yml -e approved_cause=primary_admin_down
~~~

GitHub Actions vérifie les tests Python, les scénarios HTTP, la configuration Compose, la syntaxe Ansible et le refus sans confirmation. L’exercice privilégié reste local.

## Suivre un incident et examiner une correction

Démarrer la pile avec `docker compose up -d`, puis lancer la démonstration VitalStream décrite plus bas avec `--services --verify`. Ouvrir [Grafana en lecture seule](http://127.0.0.1:3300/d/netops-live). Après la démonstration, lancer `python observability/check_dashboard.py` pour interroger les quatre panneaux via Grafana. Le tableau regroupe les désactivations observées sur 30 minutes, la route active à chaque phase et les sessions BGP. Les journaux affichent les événements les plus récents en premier. Le compteur porte sur les exécutions du laboratoire, y compris les relectures. Sans données, vérifier la collecte avant de conclure à un fonctionnement normal.

Grafana autorise la consultation anonyme sur la boucle locale. Réserver cette pile à un laboratoire local avec des données de démonstration. Éviter de publier les ports ou de monter un proxy public.

### Examiner un incident IPsec

Depuis la documentation interactive de l’API, envoyer cette requête à `POST /review`.

~~~json
{"snapshot":{"device":"edge-lab","state":{"child_sa":"down"},"metrics":{"child_sa_failures":1}}}
~~~

Le statut `pending` donne le contrôle préalable, l’action proposée, la vérification et le retour arrière. Après examen, ajouter `"approved_cause":"ipsec_sa_down"` au même niveau que `snapshot`. L’API recalcule le diagnostic et renvoie `confirmed` si la cause correspond. Une cause différente, ambiguë ou insuffisamment étayée donne `blocked`. Cette confirmation déclarative reste sans stockage, authentification ni exécution sur les équipements.

Pour une route manquante, utiliser `state.route = "absent"` et `metrics.missing_expected_prefixes = 1`. Les cas IPsec et route manquante sont testés sur données synthétiques. La démonstration en direct observe la bascule du lien primaire. Exécuter `python -m unittest` pour vérifier les procédures et le client de supervision.

## Observer un basculement VitalStream en direct

Le collecteur Linux lit le statut administratif de l’interface primaire, la route du préfixe distant et les deux sessions BGP via le socket de contrôle BIRD en mode lecture seule. Dès qu’il observe le passage du chemin primaire au secours, NetOps transmet le diagnostic à la sortie standard. Les journaux envoyés à Loki sont les lignes BIRD échantillonnées par le collecteur. Le compteur mesure les transitions administratives observées entre deux émissions. Les observations du même équipement ne constituent pas des preuves indépendantes.

Dans un premier terminal, démarrer l’API comme indiqué plus haut. Dans un second, depuis NetOps avec le même environnement Python actif et une copie de VitalStream dans ../vitalstream, lancer ce test Linux :

~~~bash
set -o pipefail
sudo bash lab/vitalstream.sh ../vitalstream | python live.py --verify
~~~

Sous Windows, le collecteur s’exécute dans WSL et le client appelle l’API Windows. Les dépendances du labo (BIRD 2, strongSwan, Mosquitto et les utilitaires réseau) sont décrites dans le [guide VitalStream](https://github.com/checkmata/VitalStream-GNS3-AWS).

~~~powershell
wsl -d Ubuntu-24.04 -u root -- bash lab/vitalstream.sh ../vitalstream | python live.py --verify
~~~

Le lanceur exécute le scénario de panne existant de VitalStream avec deux liaisons Ethernet virtuelles. Pour observer la topologie GNS3 elle-même, démarrer son lanceur habituel et, dès la création du fichier namespaces et avant la coupure, attacher le collecteur à cette exécution :

~~~bash
sudo python3 lab/observe.py --gns3-run /chemin/vers/VitalStream/evidence/gns3-ID | python live.py --verify
~~~

| Phase attendue | Observation | Diagnostic attendu |
| --- | --- | --- |
| baseline | Deux sessions établies, route primaire | Aucune cause étayée |
| failover | Interface désactivée, route de secours et voisin de secours établi | primary_admin_down |
| restored | Interface réactivée, sessions établies et retour au primaire | Aucune cause étayée |

Le diagnostic concerne la désactivation administrative observée. Le scénario ne permet pas de conclure à une rupture de câble. Le collecteur échantillonne les états et expire si une phase obligatoire manque.

### Avec Prometheus et Loki

Si le port 8000 est occupé, démarrer Uvicorn avec `--port 18080` et ajouter `--api-port 18080` à la commande `python live.py --verify`.

Depuis le répertoire du projet, lancer `docker compose up -d` et attendre que Prometheus et Loki soient prêts. Ajouter `--services` à la commande `python live.py --verify`. Le client dépose la métrique dans Pushgateway, attend son ingestion dans Prometheus, envoie les événements BIRD à Loki, puis interroge les deux services avant d’appeler l’API NetOps. Chaque exécution et phase est isolée par ses labels. Les groupes temporaires sont supprimés de Pushgateway après lecture. Les ports des services sont liés à la boucle locale. Pour arrêter la pile, exécuter `docker compose down`.
