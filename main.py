#!/usr/bin/env python3

from danbooru_netclient import NetworkClient
from dataclasses import dataclass
from datetime import datetime
import authsettings
import argparse

#
# classes
#

@dataclass
class RawPostEvent:
    model_type: str
    model_id: int
    post_id: int
    creator_id: int | None
    event_at: datetime

    @classmethod
    def from_json(cls, data):
        return cls(
            model_type=data["model_type"],
            model_id=data["model_id"],
            post_id=data["post_id"],
            creator_id=data.get("creator_id"),
            event_at=datetime.fromisoformat(data["event_at"])
        )

@dataclass
class ModAction:
    creator_id: int
    created_at: datetime
    category: str

    @classmethod
    def from_json(cls, data):
        return cls(
            creator_id=data["creator_id"],
            created_at=datetime.fromisoformat(data["created_at"]),
            category=data["category"]
        )

@dataclass
class User:
    name: str
    level: str

    def __str__(self):
        return f"{self.name} ({self.level})"

@dataclass
class PostEvent:
    event_at: datetime
    creator: User | None

    def __str__(self):
        raise NotImplementedError()

#
# event types
#

@dataclass
class UploadEvent(PostEvent):
    def __str__(self):
        return "uploaded"

@dataclass
class FlagEvent(PostEvent):
    reason: str
    category: str

    def __str__(self):
        return f"flagged ({self.category}: '{self.reason}')"

@dataclass
class AppealEvent(PostEvent):
    reason: str

    def __str__(self):
        return "appealed" + ("" if not self.reason else f" ({self.reason})")

@dataclass
class DisapprovalEvent(PostEvent):
    reason: str
    message: str | None

    def __str__(self):
        message_str = "" if self.message is None else f": {self.message}"
        return f"disapproved ({self.reason}{message_str})"

@dataclass
class ApprovalEvent(PostEvent):
    def __str__(self):
        return "approved"

@dataclass
class ReplacementEvent(PostEvent):
    new_asset_id: int
    new_url: str
    new_md5: str
    new_image_width: int
    new_image_height: int
    new_file_size: int
    new_file_ext: str

    old_asset_id: int
    old_url: str
    old_md5: str
    old_image_width: int
    old_image_height: int
    old_file_size: int
    old_file_ext: str

    def __str__(self):
        return f"replaced [asset #{self.old_asset_id} '{self.old_url}' {self.old_image_width}x{self.old_image_height} .{self.old_file_ext} {self.old_md5}] -> [asset #{self.new_asset_id} '{self.new_url}' {self.new_image_width}x{self.new_image_height} .{self.new_file_ext} {self.new_md5}]"

@dataclass
class UndeleteEvent(PostEvent):
    def __str__(self):
        return f"undeleted"

@dataclass
class DeleteEvent(PostEvent):
    def __str__(self):
        return f"deleted"

@dataclass
class BanEvent(PostEvent):
    def __str__(self):
        return "banned"

@dataclass
class UnbanEvent(PostEvent):
    def __str__(self):
        return "unbanned"

@dataclass
class RegenerateEvent(PostEvent):
    def __str__(self):
        return "regenerated image samples"

@dataclass
class RegenerateIqdbEvent(PostEvent):
    def __str__(self):
        return "regenerated IQDB"

@dataclass
class MoveFavoritesEvent(PostEvent):
    target_post_id: int

    def __str__(self):
        return f"moved favorites to post #{self.target_post_id}"

@dataclass
class NoteLockCreateEvent(PostEvent):
    def __str__(self):
        return "locked notes"

@dataclass
class NoteLockDeleteEvent(PostEvent):
    def __str__(self):
        return "unlocked notes"

@dataclass
class RatingLockCreateEvent(PostEvent):
    def __str__(self):
        return "locked rating"

@dataclass
class RatingLockDeleteEvent(PostEvent):
    def __str__(self):
        return "unlocked rating"

#
# event parsing/fetching stuff
#

def fetch_user(netclient, user_id):
    resp = netclient.get(f"users/{user_id}.json")[0]
    return User(resp["name"], resp["level_string"])

def lookup_user(netclient, users, user_id):
    if user_id is None:
        return None
    if user_id not in users:
        users[user_id] = fetch_user(netclient, user_id)
    return users[user_id]

def parse_mod_action(netclient, mod_action, users):
    if mod_action.category == "post_undelete":
        return UndeleteEvent(mod_action.created_at, lookup_user(netclient, users, mod_action.creator_id))
    elif mod_action.category == "post_delete":
        return DeleteEvent(mod_action.created_at, lookup_user(netclient, users, mod_action.creator_id))
    elif mod_action.category == "post_ban":
        return BanEvent(mod_action.created_at, lookup_user(netclient, users, mod_action.creator_id))
    elif mod_action.category == "post_unban":
        return UnbanEvent(mod_action.created_at, lookup_user(netclient, users, mod_action.creator_id))
    elif mod_action.category == "post_regenerate":
        return RegenerateEvent(mod_action.created_at, lookup_user(netclient, users, mod_action.creator_id))
    elif mod_action.category == "post_regenerate_iqdb":
        return RegenerateIqdbEvent(mod_action.created_at, lookup_user(netclient, users, mod_action.creator_id))
    elif mod_action.category == "post_note_lock_create":
        return NoteLockCreateEvent(mod_action.created_at, lookup_user(netclient, users, mod_action.creator_id))
    elif mod_action.category == "post_note_lock_delete":
        return NoteLockDeleteEvent(mod_action.created_at, lookup_user(netclient, users, mod_action.creator_id))
    elif mod_action.category == "post_rating_lock_create":
        return RatingLockCreateEvent(mod_action.created_at, lookup_user(netclient, users, mod_action.creator_id))
    elif mod_action.category == "post_rating_lock_delete":
        return RatingLockDeleteEvent(mod_action.created_at, lookup_user(netclient, users, mod_action.creator_id))

def parse_event(netclient, raw_event, users):
    if raw_event.model_type == "Post":
        return UploadEvent(raw_event.event_at, lookup_user(netclient, users, raw_event.creator_id))
    elif raw_event.model_type == "PostFlag":
        flag = netclient.get(f"post_flags/{raw_event.model_id}.json")[0]
        return FlagEvent(raw_event.event_at, lookup_user(netclient, users, raw_event.creator_id), flag["reason"], flag["category"])
    elif raw_event.model_type == "PostAppeal":
        appeal = netclient.get(f"post_appeals/{raw_event.model_id}.json")[0]
        return AppealEvent(raw_event.event_at, lookup_user(netclient, users, raw_event.creator_id), appeal["reason"])
    elif raw_event.model_type == "PostApproval":
        return ApprovalEvent(raw_event.event_at, lookup_user(netclient, users, raw_event.creator_id))
    elif raw_event.model_type == "PostDisapproval":
        disapproval = netclient.get(f"post_disapprovals/{raw_event.model_id}.json")[0]
        return DisapprovalEvent(raw_event.event_at, lookup_user(netclient, users, raw_event.creator_id), disapproval["reason"], disapproval["message"])
    elif raw_event.model_type == "PostReplacement":
        replacement = netclient.get(f"post_replacements/{raw_event.model_id}.json")[0]
        return ReplacementEvent(raw_event.event_at, lookup_user(netclient, users, raw_event.creator_id),
            replacement["media_asset_id"],
            replacement["replacement_url"],
            replacement["md5"],
            replacement["image_width"],
            replacement["image_height"],
            replacement["file_size"],
            replacement["file_ext"],
            replacement["old_media_asset_id"],
            replacement["original_url"],
            replacement["old_md5"],
            replacement["old_image_width"],
            replacement["old_image_height"],
            replacement["old_file_size"],
            replacement["old_file_ext"]
        )
    elif raw_event.model_type == "ModAction":
        mod_action_resp = netclient.get(f"mod_actions/{raw_event.model_id}.json")[0]
        mod_action = ModAction.from_json(mod_action_resp)
        return parse_mod_action(netclient, mod_action, users)

#
# main
#

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("post_id", type=int)
    args = parser.parse_args()
    
    netclient = NetworkClient("https://danbooru.donmai.us", authsettings.LOGIN, authsettings.APIKEY, "user #1054326 post events script thing", 0.2)

    raw_events = [RawPostEvent.from_json(event) for event in netclient.get(f"posts/{args.post_id}/events.json?limit=1000&search[order]=event_at_asc")[0]]
    users = {}
    events = [parse_event(netclient, event, users) for event in raw_events]

    print(f"======= Events: post #{args.post_id} =======")
    for event in events:
        print(
            f"{event.event_at}: "
            f"{"" if event.creator is None else f"{event.creator}: "}"
            f"{event}"
        )

if __name__ == "__main__":
    main()
