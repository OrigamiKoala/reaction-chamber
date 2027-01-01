//! Precipitation from solutions in which the metal is held by complexes of the precipitating anion (AgI in iodide, AgCl in
//! chloride, PbI2 in iodide). The ion product decides whether the solid forms, however little of the metal is free: the
//! complexes feed it.

use reaction_chamber_engine::vessel::*;
use std::collections::HashMap;

fn beaker() -> Vessel {
    Vessel::new(VesselConfig {
        vessel_type: "beaker-250".into(),
        capacity_ml: 250.0,
        glass_mass_g: 110.0,
        inner_radius_cm: 3.5,
        temperature_k: Some(298.15),
        room_k: Some(298.15),
        sealed: Some(false),
        stopper_pop_atm: Some(2.2),
        burst_atm: Some(6.0),
    })
}

/// Adds `ml` of an aqueous solution with the given ions (mol).
fn pour(v: &mut Vessel, ml: f64, ions: &[(&str, f64)]) {
    let mut aqueous: HashMap<String, f64> = HashMap::new();
    aqueous.insert("H2O".into(), ml / 18.07);
    for (id, n) in ions {
        aqueous.insert(id.to_string(), *n);
    }
    v.add_portion(Portion { volume_ml: ml, temperature_k: 298.15, aqueous_mol: aqueous, organic_mol: HashMap::new(), solid_mol: HashMap::new(), particles: HashMap::new(), forms: HashMap::new() }).unwrap();
}

fn run(v: &mut Vessel, secs: f64) {
    for _ in 0..(secs / 0.5).ceil() as usize {
        v.step(0.5).unwrap();
    }
}

fn solid(v: &Vessel, id: &str) -> f64 {
    v.solid_mol.get(id).copied().unwrap_or(0.0)
}

/// Silver left in solution, all forms (mol).
fn dissolved(v: &Vessel, element: &str) -> f64 {
    v.species_mol.iter().filter_map(|(id, n)| reaction_chamber_engine::ions::species_elements(id).and_then(|e| e.get(element).map(|c| *c as f64 * n))).sum()
}

const KI: &[(&str, f64)] = &[("K+", 0.030), ("I-", 0.030)];
const AGNO3: &[(&str, f64)] = &[("Ag+", 0.006), ("NO3-", 0.006)];

#[test]
fn silver_iodide_precipitates_from_excess_iodide_in_either_order() {
    let mut left = Vec::new();
    for order in [[KI, AGNO3], [AGNO3, KI]] {
        let mut v = beaker();
        pour(&mut v, 60.0, order[0]);
        pour(&mut v, 60.0, order[1]);
        run(&mut v, 60.0);
        let (s, d) = (solid(&v, "AgI(s)"), dissolved(&v, "Ag"));
        println!("AgI(s) {s:.5} mol, dissolved Ag {d:.3e} mol");
        assert!(s > 0.9 * 0.006, "most of the 6 mmol of silver is solid: {s}");
        assert!((s + d - 0.006).abs() < 1e-7, "silver is conserved");
        // 0.2 M iodide holds a few mM of silver at most with the tabulated constants (log beta 11.7 / 12.6 / 14.2, log Ksp -16.07)
        assert!(d / 0.120 < 5e-3 && d / 0.120 > 1e-6, "dissolved silver {} M", d / 0.120);
        left.push(d);
    }
    assert!((left[0] / left[1] - 1.0).abs() < 0.05, "the end state does not depend on the order: {left:?}");
}

#[test]
fn the_end_state_is_at_the_solubility_product() {
    let mut v = beaker();
    pour(&mut v, 60.0, KI);
    pour(&mut v, 60.0, AGNO3);
    run(&mut v, 60.0);
    let (g, _) = reaction_chamber_engine::activity::batch_aqueous_gamma_and_aw(&v.species_mol, v.temperature_k);
    let a = |id: &str| v.species_mol[id] / (v.solvent_volume_ml() / 1000.0) * g.get(id).copied().unwrap_or(0.0).exp();
    let m = v.minerals.iter().find(|m| m.solid_species == "AgI(s)").expect("AgI is a registered mineral");
    let log_s = (a("Ag+") * a("I-")).log10() - m.log_ksp_at(v.temperature_k);
    assert!(log_s.abs() < 0.05, "log10(IAP / Ksp) = {log_s}");
}

#[test]
fn other_complexing_pairs() {
    // stoichiometric and with excess ligand: AgCl in 0.5 M chloride, AgBr in 0.3 M bromide and PbI2 in 0.2 M iodide are solids
    for (metal, n_m, salt, anion, n_a, product) in [
        ("Ag+", 0.006, "NO3-", "Cl-", 0.060, "AgCl(s)"),
        ("Ag+", 0.006, "NO3-", "Br-", 0.036, "AgBr(s)"),
        ("Pb+2", 0.006, "NO3-", "I-", 0.030, "PbI2(s)"),
    ] {
        let z = if metal.ends_with("+2") { 2.0 } else { 1.0 };
        let mut v = beaker();
        pour(&mut v, 60.0, &[("K+", n_a), (anion, n_a)]);
        pour(&mut v, 60.0, &[(metal, n_m), (salt, z * n_m)]);
        run(&mut v, 60.0);
        println!("{product}: {:.5} of {n_m}", solid(&v, product));
        assert!(solid(&v, product) > 0.8 * n_m, "{product} {}", solid(&v, product));
    }
    // (HgI2, which should redissolve as HgI4-2, is not here: `complexes.json` has no mercury-iodide row)
}
