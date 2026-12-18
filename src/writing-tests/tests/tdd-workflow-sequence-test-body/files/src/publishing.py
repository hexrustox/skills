from dataclasses import dataclass


@dataclass(frozen=True)
class Post:
    post_id: str
    title: str
    visible: bool


class PostStore:
    def save(self, post: Post) -> None:
        raise NotImplementedError

    def get(self, post_id: str) -> Post:
        raise NotImplementedError


class PostService:
    def __init__(self, store: PostStore) -> None:
        self.store = store

    def save_draft(self, post_id: str, title: str) -> None:
        raise NotImplementedError

    def publish(self, post_id: str) -> None:
        raise NotImplementedError
