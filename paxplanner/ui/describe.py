"""Human readable, localized descriptions of buffs and effects."""

from __future__ import annotations

from typing import Any

from paxplanner.context import AppContext
from paxplanner.ui.widgets import fmt

# effects that change production buildings (productivity, extra goods, inputs, workforce, maintenance)
PRODUCTION_KEYS = {
    "productivity",
    "productivityFactor",
    "functionalEffect",
    "moduleLimitPercent",
    "additionalOutputs",
    "replaceInputs",
    "inputAmount",
    "fuelDuration",
    "workforceMaintenanceFactor",
    "maintenanceFactor",
    "replaceWorkforce",
    "neededArea",
    "addedFertility",
}


# effects shown for discoveries: production plus everything that changes the residents' needs
TECH_KEYS = PRODUCTION_KEYS | {
    "additionalNeeds",
    "consumptionModifier",
    "goodConsumption",
    "areaFertility",
    "areaFertilityPercent",
    "fertilityPercent",
    "needAttributes",
    "providedNeeds",
}


def buff_lines(
    ctx: AppContext, buff: dict[str, Any] | None, scale: float = 1.0, production_only: bool = False, keys: set[str] | None = None
) -> list[str]:
    if not buff:
        return []
    t = ctx.t
    calc = buff.get("calc", {})
    if production_only:
        keys = PRODUCTION_KEYS
    if keys is not None:
        calc = {k: v for k, v in calc.items() if k in keys}
        population = (buff.get("calc", {}).get("attributes") or {}).get("Population")
        if population and keys is TECH_KEYS:
            calc["attributes"] = {"Population": population}
    lines: list[str] = []

    def pct(value: float) -> str:
        return fmt(value * scale, 1, sign=True) + "%"

    if calc.get("productivity"):
        lines.append(t("buff.productivity", value=pct(calc["productivity"])))
    if calc.get("productivityFactor"):
        # percental productivity multiplies the total (Ashfall -75 % -> x0.25)
        lines.append(t("buff.productivity", value="×" + fmt(max(0.0, 1.0 + scale * calc["productivityFactor"] / 100.0), 2)))
    if calc.get("moduleLimitPercent"):
        lines.append(t("buff.moduleLimit", value=pct(calc["moduleLimitPercent"])))
    for extra in calc.get("additionalOutputs", []):
        product = ctx.t("buff.sameGood") if extra.get("sameAsOutput") else ctx.name(extra.get("product"))
        lines.append(
            t("buff.extraOutput", amount=fmt((extra.get("amount") or 1) * scale, 2), product=product, cycle=extra.get("cycle") or 1)
        )
    for replacement in calc.get("replaceInputs", []):
        new = ctx.name(replacement["new"]) if replacement.get("new") else t("buff.nothing")
        lines.append(t("buff.replaceInput", old=ctx.name(replacement.get("old")), new=new))
    if calc.get("inputAmount"):
        lines.append(t("buff.inputAmount", value=pct(calc["inputAmount"])))
    if calc.get("fuelDuration"):
        lines.append(t("buff.fuel", value=pct(calc["fuelDuration"])))
    if calc.get("workforceMaintenanceFactor"):
        lines.append(t("buff.workforce", value=pct(calc["workforceMaintenanceFactor"])))
    if calc.get("maintenanceFactor"):
        lines.append(t("buff.maintenance", value=pct(calc["maintenanceFactor"])))
    if calc.get("replaceWorkforce"):
        lines.append(
            t("buff.replaceWorkforce", old=ctx.name(calc["replaceWorkforce"].get("old")), new=ctx.name(calc["replaceWorkforce"].get("new")))
        )
    if calc.get("neededArea"):
        lines.append(t("buff.neededArea", value=pct(calc["neededArea"])))
    if calc.get("addedFertility"):
        lines.append(_fertility(ctx, calc["addedFertility"], calc.get("fertilityPercent"), scale))
    if calc.get("consumptionModifier"):
        lines.append(t("buff.consumption", value=pct(calc["consumptionModifier"])))
    if calc.get("workforceModifier"):
        lines.append(t("buff.residentWorkforce", value=pct(calc["workforceModifier"])))
    for workforce in calc.get("additionalWorkforces", []):
        lines.append(t("buff.additionalWorkforce", workforce=ctx.name(workforce)))
    for entry in calc.get("goodConsumption", []):
        lines.append(t("buff.goodConsumption", product=ctx.name(entry.get("product")), value=pct(entry.get("percent", 0.0))))
    for need in calc.get("additionalNeeds", []):
        lines.append(t("buff.additionalNeed", need=ctx.name(need)))
    for need in calc.get("providedNeeds", []):
        lines.append(t("buff.providedNeed", need=ctx.name(need)))
    for attribute, value in calc.get("attributes", {}).items():
        lines.append(f"{_attribute_name(ctx, attribute)} {fmt(value * scale, 1, sign=True)}")
    for attribute, value in calc.get("attributesPercent", {}).items():
        lines.append(f"{_attribute_name(ctx, attribute)} {pct(value)}")
    if calc.get("needAttributes"):
        na = calc["needAttributes"]
        products = ", ".join(ctx.name(p) for p in na.get("products", []) if p)
        for attribute, value in na.get("attributes", {}).items():
            lines.append(
                t(
                    "buff.needAttribute",
                    attribute=_attribute_name(ctx, attribute),
                    value=fmt(value * scale, 1, sign=True),
                    products=products,
                )
            )
    if calc.get("areaFertility"):
        lines.append(_fertility(ctx, calc["areaFertility"], calc.get("areaFertilityPercent"), scale))
    for entry in calc.get("areaWorkforce", []):
        lines.append(
            t("buff.areaWorkforce", workforce=ctx.name(entry.get("workforce")), value=fmt((entry.get("amount") or 0) * scale, 1, sign=True))
        )
    for entry in calc.get("passiveTradeRewards", []):
        lines.append(
            t(
                "buff.passiveTradeReward",
                reward=ctx.name(entry.get("reward")),
                rewardAmount=entry.get("rewardAmount"),
                sold=ctx.name(entry.get("sold")),
                soldAmount=entry.get("soldAmount"),
            )
        )
    if calc.get("passiveTradeProfit"):
        lines.append(t("buff.passiveTradeProfit", value=pct(calc["passiveTradeProfit"])))
    if calc.get("storageCapacity"):
        lines.append(t("buff.storage", value=fmt(calc["storageCapacity"] * scale, 0, sign=True)))
    area = ctx.data.effects.get(calc.get("functionalEffect") or -1)
    if area:
        # the buffed building gets an area effect of its own (e.g. Stables: +20 % productivity in their radius)
        inner = [line for b in area["buffs"] for line in buff_lines(ctx, ctx.data.buffs.get(b), scale, production_only, keys)]
        if inner:
            lines.append(t("buff.areaEffect", effect="; ".join(dict.fromkeys(inner))))
    return lines


def _fertility(ctx: AppContext, fertility: int, percent: float | None, scale: float) -> str:
    """A granted fertility with its share (50 %: the building produces at half its productivity)."""
    if percent is None:
        return ctx.t("buff.fertility", fertility=ctx.name(fertility))
    return ctx.t("buff.fertilityShare", fertility=ctx.name(fertility), value=fmt(percent * scale, 0) + " %")


def _attribute_name(ctx: AppContext, attribute: str) -> str:
    entry = ctx.data.need_attributes.get(attribute)
    return ctx.i18n.loca(entry) if entry else attribute


def effect_lines(
    ctx: AppContext, buffs: list[int], scale: float = 1.0, production_only: bool = False, keys: set[str] | None = None
) -> list[str]:
    lines: list[str] = []
    for guid in buffs:
        lines.extend(buff_lines(ctx, ctx.data.buffs.get(guid), scale, production_only, keys))
    # keep order, drop duplicates
    return list(dict.fromkeys(lines))


def target_summary(ctx: AppContext, targets: list[int], limit: int = 6) -> str:
    names = list(
        dict.fromkeys(ctx.name(t) for t in targets if t in ctx.data.factories or t in ctx.data.buildings or t in ctx.data.residences)
    )
    if len(names) > limit:
        return ", ".join(names[:limit]) + f" … (+{len(names) - limit})"
    return ", ".join(names)
