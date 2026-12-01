# =====================================================================
# Project Positronic — Polytemporal Cognitive Engram Memory Substrate
# Copyright (C) 2026 Shing Wong. All Rights Reserved.
# =====================================================================
# This program is DUAL-LICENSED. You may redistribute and/or modify it 
# under the terms of the GNU Affero General Public License as published by the 
# Free Software Foundation, either version 3 of the License, or (at your 
# option) any later version.
#
# Alternatively, commercial entities, multi-tenant instances, and Managed 
# Service Providers (MSPs) may utilize this program under a separate, 
# proprietary Commercial License Waiver issued directly by the copyright 
# holder, completely exempt from the network-use copyleft restrictions of 
# the AGPLv3 Section 13.
#
# This program is distributed in the hope that it will be useful, but 
# WITHOUT ANY WARRANTY; without even the implied warranty of 
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU 
# Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License 
# along with this program. If not, see <https://gnu.org>.
# =====================================================================

"""LLM-stat verb — bge/llama tiers + pooling (port of plugin llmStat.ts).

pooling is "cls" when the bge tier is ok, else "unknown". bge_url names the
address that was probed (null when unset) and bge_source says where it came
from: env | config | unset. Both the JSON and the human line carry them, so
"bge: down" is never a bare verdict with no address to check.
"""
from . import doctor


def run(dir=None) -> dict:
    """Return tiers, bge_url/bge_source and a human line for the project dir."""
    doc = doctor.run(dir)
    t = doc["tiers"]
    url, source = doc["bge_url"], doc["bge_source"]
    pooling = "cls" if t["bge"] == "ok" else "unknown"
    detail = (f"{url}, from {source}" if url else
              "no URL configured — set embed.local_url or $POSITRONIC_BGE_URL")
    return {
        "bge": t["bge"],
        "bge_url": url,
        "bge_source": source,
        "llama": t["llama"],
        "lexical": t["lexical"],
        "engram": t["engram"],
        "pooling": pooling,
        "human": (f"bge: {t['bge']} ({detail}); llama: {t['llama']}; "
                  f"lexical: {t['lexical']}; engram: {t['engram']}; "
                  f"pooling: {pooling}"),
    }