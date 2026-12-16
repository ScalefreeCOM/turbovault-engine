"""Refresh DB templates that still hold an unedited bundled model YAML template.

The model YAML templates (spec D54-D56):

- name the columns datavault4dbt adds as the project's variables do
  (``datavault4dbt.ldts_alias``, ``rsrc_alias``, ``ledts_alias``,
  ``sdts_alias``, ``is_current_col_alias``, ``is_active_alias``,
  ``stg_alias``), not ``ldts``/``rsrc``; a satellite v1's load end date and
  is-current flag, a PIT's ``hk_<satellite>``/``<ldts>_<satellite>`` columns
  and a record-tracking satellite's columns as datavault4dbt writes them;
- leave out generic descriptions with ``output.default_descriptions`` off;
- write each test only where ``output.tests`` keeps it (``data_tests()``), and
  a reference Hub's ``unique`` only where it has one key.

DB templates take precedence over the bundled files, so a workspace seeded
before this change would keep the old ones. As in ``0035``, ``0037`` and
``0039``, a template field is refreshed only when its content is
byte-identical (line endings aside) to a bundled version it replaces, i.e. the
user never edited it. Every earlier bundled version of these templates counts.
"""

from __future__ import annotations

import importlib
import logging
from typing import Any

from django.db import migrations

logger = logging.getLogger(__name__)

# (framework, entity_type, template_type) -> sha256 of every earlier bundled
# content, CRLF normalised to LF.
BUNDLED_HASHES: dict[tuple[str, str, str], frozenset[str]] = {
    ("dbt", "hub_reference", "yaml"): frozenset(
        {
            "1e476232b3788fb567d338849c1c0c2e4ed53602aa5d10746e91cf81fc9cf35f",
            "31f4e4375f7c7a56d8e59b983f73e50935f0a5af53d707f3b27008f239587e54",
            "939271641de316402ee3b42154672f1e8fccb27847aa3c1a464bbbbb293bddea",
            "be4a9a0a33b0a42ee2fd63dc66ad5b74ccf372e4f903deb15500680154601901",
            "e4979a7071cf1792eb329415c263c5f3f67182eff8f06b8cddb954ac4c95440c",
        }
    ),
    ("dbt", "hub_standard", "yaml"): frozenset(
        {
            "1974239c21edae9978ff991eb847b652e6ea88cc3fb6cfaf7a02819e4e2345e4",
            "492c3eaf8f141539d09e4a8cd935b7e28a840ede835761e2ea6b12250fc64f55",
            "60742d2a49a3f8416f0b56d0e36f334847bad055cfe85cbcb954fedf1ba3cc10",
            "6ac91846d34293b22a9804bd851ee9bad7ee9f0f410f8ca116262c66eba7060f",
            "8a6608e1eb8c7a272feb119ea41e66ece1dfc5c5f3bf3a632b8b64bc58bda19d",
        }
    ),
    ("dbt", "link_non_historized", "yaml"): frozenset(
        {
            "0c36c9a1f4d3bcec766c37b338ac7a528b192b0ea510d36ba666563498dd88e5",
            "1925e90ce04437cbd18b1fe894de3f9dae77bdaf2ed9fd9a0476df19c1b8acb7",
            "452b65f4b17dcd36ffbfd0c6703a2acb99fdf4b4744cb7a78ea7190bad990282",
            "623e7a47abbff6652b9363ebbf84e6a31f3f215ce5574bc5bf33e3962b0db1cc",
            "81b3cf674f853dd6357c01b10a4618583b760f83b583cd1354af56dac90e7a34",
            "fa20a4d49ea099ffc6fb25682c38afe2843a96c8ff4cc114708a7c1e412dc72c",
        }
    ),
    ("dbt", "link_standard", "yaml"): frozenset(
        {
            "0948e9e34a1fb18d3157c32a7faa2adb983b7cb68e5ce05614f57e2516861780",
            "1003f8b106809848c1a50c0082aafea87595ee350bc4b59f7bae53be49aa57d2",
            "11242e66f39276f29ef3d1bd622bf51344f07d88f459cd238064c87a4062e26c",
            "22e77edbd59a5d96f510bff4be0c8abb61ae4de4cfce1d6f947bea7ddfc94a7f",
            "6ea541c12b4a168d7721244c3a0499c60d16e0b4b4ccd4a9b106e163105069aa",
            "ff019d02b4af9b4a03bca2cd3607bf1d9dd34ee71e87e6a98399f6faac2ad005",
        }
    ),
    ("dbt", "pit", "yaml"): frozenset(
        {
            "1391700b489f49dd6eac037bb543c8ec74cf7e2177edc8d17a35390fcfc0b82d",
            "18cd4e8f096aa39d4473fedd475e01b77736424554a8b91e50e643a7943b0fb5",
            "967662ee2cff35dd8c7c7f8e14e198df176ec04ccb38e8b482fa7239c6da3c9f",
            "c96743ec71edf761f60fbbb6f25e4ce0e89c296808cfdca5228aa6d1fc982f15",
        }
    ),
    ("dbt", "reference_table", "yaml"): frozenset(
        {
            "404c1ebc040c1e1cfb2ba6a2885d8088f0f7c8d842b89633c2ddcc97b7af582f",
            "703372f1d5a7db749cb03a8fb2ca6e437b096680c81b3888be45d4a26741a486",
            "dd71937b23ebac5fdc854227dbcfd4df92720f23c45559f0c9651ca6f5295030",
        }
    ),
    ("dbt", "satellite_effectivity", "yaml"): frozenset(
        {
            "39c61d3aa0d56c3b6db4a8b14795dcbd8bed4cdb07b6db0fa4d9eed64b6fdf1d",
            "4943ebb5466ae2d0e5d6906463ceb141580d85cbae2677a46ee95de3ea3d9aeb",
            "a825cb28136637db4a9ec853bb91015973327857571e7a2dc024f25d51ca3e50",
            "ad3f39c279f402b65970a9c006b55b5999a9e3a5c8119ae6371a931fad9f3b45",
            "ae42ee8bfa43ec36a7894f533bf35bc1f6985dcee08ba4dd4fa365dfdb5b4f5f",
            "e8c06263b1ee147187705086c212cb52a6eb115566e445f73b9dc9d01d00d7ac",
        }
    ),
    ("dbt", "satellite_multi_active", "yaml"): frozenset(
        {
            "10574daba08917db63f2a347c6e1a8a36d2f4525e88786880738dae95ee1f576",
            "1ce0c6e37c748596f8c650034f73ac6f6116e523cd8c8f2ad2627090ed0f9796",
            "2fd2764901e6aa94c3d94645f49d81b622830d26b550720bab8a9da26d3507d8",
            "7a61cdbe7d328bc25764c104c050bee5861b15eb9a7614a71d79b351c320a596",
            "a0af410db92b4e1e8c0315448e1786ff24c209284011995b474b01754725da9d",
            "d446f6a54dbd05e8c20148fb44bd5c1b47b7eaf54523c20acb5dc9bcbcb0736a",
        }
    ),
    ("dbt", "satellite_non_historized", "yaml"): frozenset(
        {
            "3296adf953b36043f9330a6ba808d0c256e5e7e0f742ea65c453fad6694452fd",
            "739fc5f001fe0eb99fe39b7dc0df50a7df1e26c968d7c154a154fda875aadceb",
            "b249ff1621c9aa06645aa7e8a39e89673cb903fdf765fe9773dea4b5ea9fd177",
            "bd0681a4f4798585fe36af98306c149c68066dc27b9ff6fe13f68c5894e93697",
            "c67f7720ac6026a4bf360e525ef5ce31430dd3a6b0c5d2c754c868befece4c0d",
            "d781897573248ec0712d558029835bfd4aa5ccf9934ed8e1e75ae5e1d7fae79a",
        }
    ),
    ("dbt", "satellite_record_tracking", "yaml"): frozenset(
        {
            "042b5f8dbec387391767f77d2fd4fc72fc2bf9bbfc149a146df2ccd168d5923f",
            "280380672ad9c702159ccf702eb60ecd2e28661eebf993f8861c67c1efc55af6",
            "500eb7f7d12526ffda2dd00b6210ab9861e6fbee842c6781aa5bf37a80ff8d52",
            "6198930f3be6bd90f1fe3e07db1855a227105f176ab67e794e4c566e9bdd312f",
            "9806c7a0fa04caafe6315d3a9cd32a08c7da803d4b4b7e81b6a6584e3607c106",
            "b2cf12ae65633052126374c2a44aff9f5c30304d779a77f3bec93b08f51b6b98",
        }
    ),
    ("dbt", "satellite_reference", "yaml"): frozenset(
        {
            "24a90331649f678b351ce225f8fcc785b120ef4708daefdaf045e7eee758bbc3",
            "290ceb15c976a75d3355886e08b374d1c48980578c792af0983c7854636b095a",
            "345698499ae4cfd16555afa7094e9254bca36adc23339d46ed0189957ae0540c",
            "8ad2c80d7f5e24d4fddad234561255bd6820c3a419159151b424832fba80cac3",
            "e3fe4dd6f039030da5e3640d1466219853ac227b219c268c7a89ef52b209b6e8",
            "ee7948d713cc5c07a15e022756c80fbc5d1bdef751f29c77c22c73bf832407af",
        }
    ),
    ("dbt", "satellite_standard", "yaml"): frozenset(
        {
            "1d3cf03259cc4188f1b74b18312bbff90924cca592582103ffd0d84ae21523de",
            "4c67b4a6cf1fe21afc458f7fe11f91d27eef4b92efbfb5777b4eb72ed27fb521",
            "6085a8f6c6f45b1d71186a507108cda01eadee011f813b9b027c22c45ffb7f6a",
            "8745e3a92c1fc3425e03310fa71f76b92ae2b3fea4f06f7b300ee6f7253fa179",
            "b3b8b8272c39c12db3277ef30b9b91d27a4c078c2d594aa0d115b53c62df038b",
            "e745b80f4569b1c95449f32ab3d3a4ed6d8b962e3d4d1c89e87fc598d0d57980",
        }
    ),
    ("dbt", "satellite_v1", "yaml"): frozenset(
        {
            "16375ae9d426fd745a81669949828cdcc5c09d987948a9dc133acce9baef7329",
            "4ecfdccfb62902ddaa2f8aef01194f191c05652c02ff2e4e757c0d3c702f9f2a",
            "4524aaef9f04afdd37eb8696b699893e3f1bcfc88b11d3f9da2dd34ba11c01be",
            "8e67764cd5a9b985f69bfd3e80c5a8d47ecc3eb9758bb4045ea5f5c2f9a9bbf9",
            "a1cf45aab83de653082c6c4c36f48382666e6f89ad79d59c5af3f4ece86ebabe",
            "bf7c964104ffffcfe64db243ba53370a31787f8b5aca78086ffb4cfdfa920002",
        }
    ),
    ("dbt", "snapshot_control_v0", "yaml"): frozenset(
        {
            "8c11ca7d304b78f114c3fd70bb290141a0daf2f864b5651b023bb9f23918e1be",
            "a80e12c36af24d0fd0f1528c4eab3bf14a872e6aeec4f55744e77f4f1d40e01d",
            "d8bfaa8f1448edd37d3aefe6e57365f4c239778cd75727fa0aad87b01ee5d9af",
            "e6d7dfb60574b3991252f13b73d9902b347effae81512e4ffa2831a3b26987c4",
            "f1cee51f79ccfe6facea0eaaabf2e1ebe0633bb462b05d6ee6bd0d3a34b653f1",
        }
    ),
    ("dbt", "snapshot_control_v1", "yaml"): frozenset(
        {
            "6c68ee46fb2da40fac0e586e52496098363db942d867a8ac3131c1f957df35f4",
            "9d707ea2ae545173c198834159020c15a5ede772df8e9000846ddd4ce8cb2a8d",
            "a4316b16e03494d52a9a7c9d2d702ea87e565e24920684691f33c02dc0ca7b98",
            "ac29f41d5758d0b97f58c7d6e9de12e89ed6ca4dc06bfc057f38d56ad42f714b",
            "e3280d9fcb111786cfcca8472e343edb5760a6bb493cd3544fe28773c0ed7f51",
        }
    ),
    ("dbt", "stage", "yaml"): frozenset(
        {
            "1148994d1fd726972ea20c41a96f8f39b883ea110940763d82291abb1dce2a91",
            "4904c897e75b9e6b282af3c36ee8d0f81d219e6194fbab87f349cc62aaa506b2",
            "8725b9b2767cb83a29a89c0963f1fd38b0c65c33fec56049b68d85bbbaba6b35",
            "a56675be0ee102a64d898a3d2a12aca63c76a8da70725e45dd3a6aaffaed58c2",
        }
    ),
}


def refresh_bundled_templates(apps: Any, schema_editor: Any) -> None:
    """Replace unedited copies of the previous models with the current bundle."""
    from engine.services.generation.template_resolver import bundled_templates

    content_hash = importlib.import_module(
        "engine.migrations.0027_refresh_templates_after_235"
    )._content_hash

    model_template = apps.get_model("engine", "ModelTemplate")
    field_by_type = {"sql": "sql_template_content", "yaml": "yaml_template_content"}

    refreshed = 0
    for template in bundled_templates("dbt"):
        superseded = BUNDLED_HASHES.get(
            ("dbt", template.entity_type, template.template_type)
        )
        if not superseded:
            continue
        field_name = field_by_type[template.template_type]
        current = template.path.read_text(encoding="utf-8")
        for row in model_template.objects.filter(
            framework="dbt", entity_type=template.entity_type
        ):
            if content_hash(getattr(row, field_name)) in superseded:
                setattr(row, field_name, current)
                row.save(update_fields=[field_name])
                refreshed += 1
    if refreshed:
        logger.info("Refreshed %d unedited bundled template field(s)", refreshed)


class Migration(migrations.Migration):
    dependencies = [
        ("engine", "0040_snapshot_v0_in_dbt_pit_satellite_v1"),
    ]

    operations = [
        migrations.RunPython(
            refresh_bundled_templates, reverse_code=migrations.RunPython.noop
        ),
    ]
