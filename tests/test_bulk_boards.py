import bulk_boards

def test_directory_parser_deduplicates_and_ranks():
    raw = "ats,slug,company_name,open_jobs\nashby,abc,ABC Media,5\nashby,abc,ABC Media,5\nlever,xyz,Generic,100\nworkable,invalid/slash,Bad,999\n"
    rows = bulk_boards.parse_directory(raw,set(),set(),lambda x:x.lower())
    assert len(rows) == 2
    assert rows[0]["key"] == "bulk-ashby-abc"
    assert len(bulk_boards.parse_directory(raw,{"ashby-abc"},set(),lambda x:x.lower())) == 1
