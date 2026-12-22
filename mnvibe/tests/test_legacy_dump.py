"""Reading the old Drupal site's dumps: mysqldump's and Drupal's Backup and Migrate module's read the same."""

import gzip

from mnvibe.legacy.dump import read_tables

MYSQLDUMP = """-- MySQL dump 10.13
CREATE TABLE `node_field_data` (
  `nid` int unsigned NOT NULL,
  `type` varchar(32) NOT NULL,
  `title` varchar(255) NOT NULL,
  `uid` int unsigned DEFAULT NULL,
  PRIMARY KEY (`nid`,`type`)
) ENGINE=InnoDB;
INSERT INTO `node_field_data` VALUES (2912,'promoter','Groove Scenario',NULL),(2913,'release','It''s 1999',8);
"""

BACKUP_AND_MIGRATE = """-- Generator: Backup and Migrate
CREATE TABLE `node_field_data` (   `nid` int unsigned NOT NULL,   `type` varchar(32) NOT NULL,   `title` varchar(255) NOT NULL,   `uid` int unsigned DEFAULT NULL,   PRIMARY KEY (`nid`,`type`) ) ENGINE=InnoDB;
INSERT INTO `node_field_data` VALUES ('2912','promoter','Groove Scenario',null),('2913','release','It''s 1999','8');
"""


def test_both_dump_formats_read_the_same(tmp_path):
    rows = []
    for name, text in (("a.sql", MYSQLDUMP), ("b.mysql.gz", BACKUP_AND_MIGRATE)):
        path = tmp_path / name
        if name.endswith(".gz"):
            with gzip.open(path, "wt", encoding="utf-8") as f:
                f.write(text)
        else:
            path.write_text(text, encoding="utf-8")
        rows.append(read_tables(path, ["node_field_data"])["node_field_data"])
    # Numbers in integer columns are numbers, quotes inside text are kept, and null is None however it's written.
    assert rows[0] == rows[1] == [{"nid": 2912, "type": "promoter", "title": "Groove Scenario", "uid": None},
                                  {"nid": 2913, "type": "release", "title": "It's 1999", "uid": 8}]
