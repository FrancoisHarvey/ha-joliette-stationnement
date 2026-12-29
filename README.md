# Stationnement de nuit Joliette, pour Home Assistant

Indique si le stationnement de nuit dans la rue est permis à Joliette en hiver, selon la [carte interactive de la Ville](https://www.joliette.ca/services/citoyens/transport-stationnement-et-accessibilite#stationnement-hivernal-2026-2027).

> Projet non officiel. En cas de doute, la Ville fait foi : carte interactive ou 450 960-INFO (4636). La signalisation dans la rue s'applique toujours, même quand le stationnement de nuit est permis.

## La règle

Du 15 novembre au 15 avril, il est interdit de stationner dans la rue de minuit à 7 h, sauf si la Ville lève l'interdiction. La levée se décide par zone, pour une seule nuit, et elle est publiée au plus tard à 17 h.

- **Zone A** : centre-ville
- **Zone B** : au nord de la route 158, sauf la zone A
- **Zone C** : au sud de la route 158

La carte de la Ville permet de trouver sa zone par adresse.

## Installation

**Manuelle** : copier `custom_components/joliette_stationnement` dans le dossier `config/custom_components/` de Home Assistant, puis redémarrer.

**HACS** : ajouter `https://github.com/FrancoisHarvey/ha-joliette-stationnement` dans HACS > Dépôts personnalisés (type *Intégration*), l'installer, puis redémarrer.

Ensuite : Paramètres > Appareils et services > Ajouter une intégration > **Stationnement de nuit Joliette**.

## Les capteurs

Il y a un capteur par zone, par exemple `binary_sensor.joliette_stationnement_permis_zone_b`. L'identifiant peut différer si Home Assistant n'est pas en français.

| État | Signification |
|---|---|
| `on` | Permis |
| `off` | Interdit |
| `unknown` | Incertain : voir l'attribut `raison` |
| `unavailable` | Carte de la Ville inaccessible ou méconnaissable |

**Seul `on` veut dire que c'est permis.** L'état porte sur la nuit en cours avant 7 h, puis sur la prochaine nuit.

Attributs : `nuit_du`, `nuit_au`, `derniere_mise_a_jour` et `raison` :

- `ok` : la carte a été mise à jour pour cette nuit
- `interdit_par_defaut` : la carte affiche encore « Interdit » et n'a pas été mise à jour pour cette nuit. L'interdiction s'applique tant qu'aucune levée n'est publiée.
- `en_attente` : la carte affiche encore l'« Autorisé » d'une nuit précédente (normal avant 17 h)
- `perime` : même chose, mais il est passé 17 h
- `non_reconnu` : la carte est contradictoire ou a changé de format
- `hors_saison` : l'interdiction hivernale ne s'applique pas

La carte est vérifiée toutes les 15 minutes. Avant 17 h, la Ville peut encore changer sa décision : un « Interdit » peut devenir « Permis ».

## Exemple : avis le soir si ce n'est pas permis

Adapter la zone et le service de notification. L'avis part aussi quand l'état est incertain.

```yaml
alias: Stationnement de nuit à Joliette
triggers:
  - trigger: time
    at: "18:00:00"
conditions:
  - condition: template
    value_template: >
      {{ not is_state('binary_sensor.joliette_stationnement_permis_zone_b', 'on')
         and state_attr('binary_sensor.joliette_stationnement_permis_zone_b', 'raison') != 'hors_saison' }}
actions:
  - action: notify.notify
    data:
      title: Stationnement de nuit
      message: >
        {% if is_state('binary_sensor.joliette_stationnement_permis_zone_b', 'off') %}
        Interdit dans la rue cette nuit, de minuit à 7 h.
        {% else %}
        État inconnu : vérifier auprès de la Ville (450 960-4636) avant de stationner dans la rue.
        {% endif %}
```

## Tests

```
pip install pytest-homeassistant-custom-component
pytest
```

`tests/test_parser.py` fonctionne avec `pytest` seul.
