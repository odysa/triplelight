"""Collector roots. The source manifests bind build inputs, not compiler output."""
SOURCES = dict(
    seg="973ba47088100583a7409e33ed18149d66ca74785c516f77cd708a17e193abdf",
    coarse="0eb0316700a64446f4526ec9490c2d94cfb1c757f76d6eb5c08207a956d79e32",
    historical="e4ff3cd4a5830a6684f4e61906874a1d610bdcd4b172cfb34d2e6dc954aa3625",
    fixture="939a4b2ffa4d4f93a0378c77cbbf11db6f4fb7cad7c388bf42819f29b34a5d0c",
)
EXPECTED = "0f9ff3fa2eba3a9e422ad8f26dd0d2cbae8a998d5f7780bdb581e557ca31bb23"
REAL = dict(
    seg=["4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8",8004449712],
    coarse=["61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50",4814939928],
)
