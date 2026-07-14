"""Tests for the content-based boilerplate filter in build_external_records."""

from lino_corpus_ingest import (
    FetchedPage,
    HtmlSitemapSource,
    build_external_records,
)

_ENTRY = HtmlSitemapSource(
    source_id_prefix="sprpages-",
    title_prefix="SPR Pages",
    source_type="external_reference",
    product_scope="science",
    authority_tier=4,
    base_url="https://www.sprpages.nl",
    sitemap_url="https://www.sprpages.nl/sitemap",
    license="permission",
)

# Shared footer text that appears on every page — should be dropped.
_FOOTER = "SPR-Pages header section repeated on every page of the site."

# Unique content for each page (long enough to survive the min-chunk filter).
_UNIQUE = [
    "Kinetics describes how analyte molecules bind to and dissociate from the "
    "immobilised ligand over time. The association rate constant k_on and "
    "dissociation rate constant k_off together determine the equilibrium "
    "dissociation constant KD = k_off / k_on.",
    "Immobilisation is the process of attaching a ligand to the sensor chip "
    "surface. Common methods include amine coupling via NHS/EDC chemistry, "
    "streptavidin-biotin capture, and His-tag capture on NTA chips.",
    "Regeneration removes the bound analyte from the sensor surface so the "
    "same ligand surface can be reused for multiple injection cycles. "
    "Scouting for the right regeneration condition is a critical step.",
    "Reference subtraction corrects for bulk refractive index changes and "
    "non-specific binding by subtracting the signal from an unmodified flow "
    "cell or a surface with an irrelevant ligand.",
    "Curve fitting applies a binding model such as the 1:1 Langmuir model to "
    "the double-referenced sensorgrams in order to extract rate constants. "
    "Residuals should be randomly distributed around zero for a good fit.",
    "Concentration series experiments use a dilution series of analyte "
    "concentrations to improve confidence in the fitted kinetic parameters. "
    "Single-cycle kinetics is an alternative that uses a single injection "
    "ramp instead of multiple separate cycles.",
]

# Distinct per-page bibliography entries (References regression).
_REFERENCES = [
    "(1) Graphpad Prism (1998). (2) BIACORE AB Technology Handbook (1998). "
    "(3) Chaiken I, Rose S, Karlsson R. Analysis of macromolecular interactions "
    "using immobilised ligands. Anal Biochem. 1992;201(2):197-210.",
    "(1) Morton TA, Myszka DG. Kinetic analysis of macromolecular interactions "
    "using surface plasmon resonance biosensors. Methods Enzymol. 1998;295:268-294. "
    "(2) O'Shannessy DJ, Winzor DJ. Interpretation of deviations from "
    "pseudo-first-order kinetic behavior in the characterization of ligand "
    "binding by biosensor technology. Anal Biochem. 1996;236(2):275-283.",
    "(1) Schuck P. Use of surface plasmon resonance to probe the equilibrium "
    "and dynamic aspects of interactions between biological macromolecules. "
    "Annu Rev Biophys Biomol Struct. 1997;26:541-566. "
    "(2) Nieba L, Krebber A, Pluckthun A. Competition BIAcore for measuring "
    "true affinities: large differences from values determined from binding "
    "kinetics. Anal Biochem. 1996;234(2):155-165.",
    "(1) Myszka DG. Improving biosensor analysis. J Mol Recognit. "
    "1999;12(5):279-284. (2) Rich RL, Myszka DG. Advances in surface plasmon "
    "resonance biosensor analysis. Curr Opin Biotechnol. 2000;11(1):54-61. "
    "(3) Karlsson R, Roos H, Fagerstam L, Persson B. Kinetic and concentration "
    "analysis using BIA technology. Methods. 1994;6(2):99-110.",
    "(1) Karlsson R, Falt A. Experimental design for kinetic analysis of "
    "protein-protein interactions with surface plasmon resonance biosensors. "
    "J Immunol Methods. 1997;200(1-2):121-133. "
    "(2) Andrade JD, Hlady V. Protein adsorption and materials biocompatibility: "
    "a tutorial review and suggested hypotheses. Adv Polym Sci. 1986;79:1-63.",
    "(1) Johnsson B, Lofas S, Lindquist G. Immobilization of proteins to a "
    "carboxymethyldextran-modified gold surface for biospecific interaction "
    "analysis in surface plasmon resonance sensors. Anal Biochem. "
    "1991;198(2):268-277. (2) Lofas S, Johnsson B. A novel hydrogel matrix on "
    "gold surfaces in surface plasmon resonance sensors for fast and efficient "
    "covalent immobilization of ligands. J Chem Soc Chem Commun. 1990:1526-1528.",
]


def _make_page(index: int) -> FetchedPage:
    unique_text = _UNIQUE[index]
    url = f"https://www.sprpages.nl/page-{index}"
    title = f"Page {index}"
    html = (
        f"<h1 id='top'>{title}</h1>"
        f"<p>{unique_text}</p>"
        f"<h2 id='footer'>SPR-Pages header</h2>"
        f"<p>{_FOOTER}</p>"
    )
    return FetchedPage(url=url, title=title, html=html)


def _make_page_with_references(index: int) -> FetchedPage:
    unique_text = _UNIQUE[index]
    ref_text = _REFERENCES[index]
    url = f"https://www.sprpages.nl/topic-{index}"
    title = f"Topic {index}"
    html = (
        f"<h1 id='top'>{title}</h1>"
        f"<p>{unique_text}</p>"
        f"<h2 id='references'>References</h2>"
        f"<p>{ref_text}</p>"
    )
    return FetchedPage(url=url, title=title, html=html)


def test_boilerplate_filter_drops_shared_footer_keeps_unique_content() -> None:
    pages = tuple(_make_page(i) for i in range(6))
    records = build_external_records(pages, _ENTRY)

    contents = [str(r["content"]) for r in records]

    for content in contents:
        assert _FOOTER.lower() not in content.lower(), (
            f"Boilerplate footer survived in record content: {content!r}"
        )

    for unique in _UNIQUE:
        fragment = unique.split(".")[0].strip()
        assert any(fragment.lower() in c.lower() for c in contents), (
            f"Unique content lost for fragment: {fragment!r}"
        )


def test_boilerplate_filter_keeps_same_title_distinct_content() -> None:
    pages = tuple(_make_page_with_references(i) for i in range(6))
    records = build_external_records(pages, _ENTRY)

    ref_records = [
        r for r in records if str(r.get("title", "")).lower() == "references"
    ]

    assert len(ref_records) == len(_REFERENCES), (
        f"Expected {len(_REFERENCES)} References records, got {len(ref_records)}. "
        f"The content-only boilerplate filter must not drop sections based on title."
    )

    ref_contents = [str(r["content"]) for r in ref_records]
    for ref in _REFERENCES:
        fragment = ref.split(".")[0].strip()
        assert any(fragment.lower() in c.lower() for c in ref_contents), (
            f"Bibliography fragment lost: {fragment!r}"
        )
